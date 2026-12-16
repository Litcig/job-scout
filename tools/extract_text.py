"""공고 첨부파일(PDF·HWP·HWPX·DOCX·ZIP)에서 글자를 뽑아 .txt 로 저장합니다.

사용: python tools/extract_text.py <파일 또는 폴더> [...]
- ZIP 은 풀어서 안의 파일을 처리합니다(한글 파일명 복원).
- HWP(한글 2002~)는 문서 본문과 표 안의 글자를 그대로 꺼냅니다. 그림 속 글자는 읽지 못합니다.
- PDF 는 PyMuPDF(fitz)가 있으면 페이지 번호를 붙여 꺼냅니다.
결과: 원본 옆에 '<원본이름>.txt'. 마지막에 파일별 글자 수를 출력합니다(0이면 그림 문서일 수 있음).
"""
from __future__ import annotations

import html
import re
import struct
import sys
import zipfile
import zlib
from pathlib import Path

HWPTAG_PARA_TEXT = 67


def _hwp_records(data: bytes):
    i = 0
    while i + 4 <= len(data):
        header = struct.unpack_from("<I", data, i)[0]
        tag, size = header & 0x3FF, (header >> 20) & 0xFFF
        i += 4
        if size == 0xFFF:
            size = struct.unpack_from("<I", data, i)[0]
            i += 4
        yield tag, data[i:i + size]
        i += size


def _para_text(raw: bytes) -> str:
    out, i = [], 0
    chars = struct.unpack(f"<{len(raw) // 2}H", raw[:len(raw) // 2 * 2])
    while i < len(chars):
        c = chars[i]
        if c < 32:
            if c in (9,):
                out.append("\t")
            elif c in (10, 13):
                out.append("\n")
            # 확장 제어문자(표·그림 등)는 8글자 길이
            if c in (1, 2, 3, 11, 12, 14, 15, 16, 17, 18, 21, 22, 23):
                i += 8
                continue
            if c in (4, 5, 6, 7, 8, 19, 20, 9):
                i += 8
                continue
            i += 1
            continue
        out.append(chr(c))
        i += 1
    return "".join(out)


def hwp_text(path: Path) -> str:
    import olefile
    ole = olefile.OleFileIO(str(path))
    header = ole.openstream("FileHeader").read()
    flags = struct.unpack_from("<I", header, 36)[0]
    compressed, encrypted = bool(flags & 1), bool(flags & 2)
    if encrypted:
        raise RuntimeError("암호가 걸린 HWP")
    distributed = bool(flags & 4)
    sections = sorted(
        (e for e in ole.listdir() if e[0] in ("BodyText", "ViewText") and e[1].startswith("Section")),
        key=lambda e: (e[0] != "BodyText", int(e[1][7:])))
    if distributed:
        raise RuntimeError("배포용(읽기 전용) HWP라 글자를 꺼낼 수 없음")
    parts = []
    for entry in sections:
        if entry[0] != "BodyText":
            continue
        data = ole.openstream(entry).read()
        if compressed:
            data = zlib.decompress(data, -15)
        for tag, body in _hwp_records(data):
            if tag == HWPTAG_PARA_TEXT:
                t = _para_text(body).strip()
                if t:
                    parts.append(t)
    return "\n".join(parts)


def hwpx_text(path: Path) -> str:
    z = zipfile.ZipFile(path)
    names = sorted((n for n in z.namelist() if re.match(r"Contents/section\d+\.xml", n)),
                   key=lambda n: int(re.search(r"\d+", n).group()))
    out = []
    for n in names:
        xml = z.read(n).decode("utf-8", "ignore")
        for para in re.findall(r"<hp:p[ >].*?</hp:p>", xml, re.S):
            t = "".join(re.findall(r"<hp:t[^>]*>(.*?)</hp:t>", para, re.S))
            t = html.unescape(re.sub(r"<[^>]+>", "", t)).strip()
            if t:
                out.append(t)
    return "\n".join(out)


def docx_text(path: Path) -> str:
    xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf-8", "ignore")
    return "\n".join(html.unescape(re.sub(r"<[^>]+>", "", p)) for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S))


def pdf_text(path: Path) -> str:
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz  # PyMuPDF 옛 이름
    doc = fitz.open(str(path))
    return "\n".join(f"\n[{i}P]\n{page.get_text()}" for i, page in enumerate(doc, 1))


def unzip(path: Path) -> list[Path]:
    out_dir = path.with_suffix("")
    out_dir.mkdir(exist_ok=True)
    files = []
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if not info.flag_bits & 0x800:  # UTF-8 표시가 없으면 한글 윈도우 인코딩
                try:
                    name = name.encode("cp437").decode("cp949")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    pass
            target = out_dir / Path(name).name
            target.write_bytes(z.read(info))
            files.append(target)
    return files


HANDLERS = {".hwp": hwp_text, ".hwpx": hwpx_text, ".docx": docx_text, ".pdf": pdf_text}


def sniff(path: Path) -> str:
    head = path.read_bytes()[:8]
    if head.startswith(b"%PDF"):
        return ".pdf"
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return ".hwp"
    if head.startswith(b"PK"):
        try:
            names = zipfile.ZipFile(path).namelist()
        except zipfile.BadZipFile:
            return ""
        if any(n.startswith("Contents/section") for n in names):
            return ".hwpx"
        if "word/document.xml" in names:
            return ".docx"
        return ".zip"
    return path.suffix.lower()


def process(path: Path, report: list):
    if path.is_dir():
        for p in sorted(path.iterdir()):
            if p.suffix != ".txt":
                process(p, report)
        return
    kind = sniff(path)
    if kind == ".zip":
        for p in unzip(path):
            process(p, report)
        return
    handler = HANDLERS.get(kind)
    if not handler:
        report.append((path, "지원하지 않는 형식"))
        return
    try:
        text = handler(path)
    except Exception as e:  # 한 파일이 실패해도 나머지는 계속
        report.append((path, f"실패: {e}"))
        return
    Path(str(path) + ".txt").write_text(text, encoding="utf-8")
    report.append((path, f"{len(text):,}자"))


if __name__ == "__main__":
    report: list = []
    for arg in sys.argv[1:]:
        process(Path(arg), report)
    for path, result in report:
        print(f"{path}: {result}")
