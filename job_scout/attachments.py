"""적합도 높은 새 공고의 첨부파일(공고문·과업지시서)을 받아 글자만 뽑아 둡니다.

사용: python -m job_scout.attachments [보고서 폴더(기본 reports)]
- reports/latest.json 의 공고마다 tools/download_attachments.js(브라우저)로 첨부파일을 받고,
  tools/extract_text.py 로 글자를 뽑아 reports/docs/<날짜>/<번호>/ 에 .txt 로 저장합니다.
- 원본 파일은 저장소에 올리지 않습니다(용량). 글자 파일만 남깁니다.
- latest.json 의 각 공고에 "docs"(글자 파일 목록)와 "docs_note"(실패 이유)를 적어 둡니다.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOWNLOADER = ROOT / "tools" / "download_attachments.js"
EXTRACTOR = ROOT / "tools" / "extract_text.py"
MAX_NOTICES = 20  # 하루 최대 처리 건수
MAX_CHARS = 120_000  # 공고 하나의 글자 파일 합계 상한(아주 큰 첨부는 잘라 둠)


def fetch_docs(url: str, dest: Path) -> tuple[list[str], str]:
    with tempfile.TemporaryDirectory() as tmp:
        try:
            out = subprocess.run(["node", str(DOWNLOADER), url, tmp], capture_output=True, text=True, timeout=300)
            result = json.loads((out.stdout.strip().splitlines() or ["{}"])[-1])
        except (subprocess.TimeoutExpired, json.JSONDecodeError) as e:
            return [], f"내려받기 실패({type(e).__name__})"
        if not result.get("saved"):
            return [], result.get("error") or "첨부파일을 찾지 못함"
        subprocess.run([sys.executable, "-I", str(EXTRACTOR), tmp], capture_output=True, text=True, timeout=300)
        dest.mkdir(parents=True, exist_ok=True)
        docs, total = [], 0
        for txt in sorted(Path(tmp).rglob("*.txt")):
            text = txt.read_text(encoding="utf-8", errors="ignore")
            if not text.strip():
                continue
            text = text[: max(0, MAX_CHARS - total)]
            total += len(text)
            name = txt.relative_to(tmp).as_posix().replace("files/", "").replace("/", "__")
            (dest / name).write_text(text, encoding="utf-8")
            docs.append(name)
        note = "" if docs else "글자를 뽑지 못함(그림 문서·배포용 HWP 등)"
        return docs, note


def main(argv=None) -> int:
    folder = Path((argv or sys.argv[1:] or ["reports"])[0])
    latest = folder / "latest.json"
    data = json.loads(latest.read_text(encoding="utf-8"))
    base = folder / "docs" / data["date"]
    if base.exists():
        shutil.rmtree(base)
    for i, n in enumerate(data["notices"][:MAX_NOTICES], 1):
        dest = base / f"{i:02d}"
        docs, note = fetch_docs(n["url"], dest)
        n["docs_dir"] = dest.relative_to(folder).as_posix()
        n["docs"] = docs
        n["docs_note"] = note
        print(f"[{i}] {n['title'][:40]}: 글자 파일 {len(docs)}개 {note}", file=sys.stderr)
    latest.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("NODE_PATH", "")
    raise SystemExit(main())
