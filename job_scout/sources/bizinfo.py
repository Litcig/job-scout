"""기업마당 지원사업 공고.

- 키 없이(기본): 기업마당 '지원사업 공고' 목록 페이지(진행 중 공고, 한 페이지 15건)를 읽습니다.
- API: BIZINFO_API_KEY 환경변수(기업마당 API 인증키)가 있으면 API를 씁니다.
"""
from __future__ import annotations

import os
import re
import time
import urllib.parse

from ..models import Notice
from ..util import WebSession, clean_text, http_get_json, last_date_in, parse_posted

SOURCE = "bizinfo"
API_URL = "https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do"
SITE = "https://www.bizinfo.go.kr"
LAST_NOTE = ""  # 이번 수집에 대한 참고 사항(예: 일부만 수집)


def to_notice(it: dict) -> Notice:
    period = clean_text(it.get("reqstBeginEndDe"))
    url = it.get("pblancUrl") or ""
    if url.startswith("/"):
        url = SITE + url
    org = clean_text(it.get("excInsttNm")) or clean_text(it.get("jrsdInsttNm"))
    if it.get("jrsdInsttNm") and it.get("excInsttNm") and it["jrsdInsttNm"] != it["excInsttNm"]:
        org = f"{clean_text(it['jrsdInsttNm'])} / {clean_text(it['excInsttNm'])}"
    return Notice(
        source=SOURCE,
        title=clean_text(it.get("pblancNm")),
        url=url,
        org=org,
        budget_text="공고문 참조",
        deadline=last_date_in(period),
        deadline_text=period,
        summary=clean_text(it.get("bsnsSumryCn"), limit=200),
        target=clean_text(it.get("trgetNm")),
        extra={"category": clean_text(it.get("pldirSportRealmLclasCodeNm")),
               "hashtags": clean_text(it.get("hashtags"))},
    )


def collect_api(count: int = 500, fetch=http_get_json, **_) -> list[Notice]:
    key = os.environ.get("BIZINFO_API_KEY")
    if not key:
        raise RuntimeError("BIZINFO_API_KEY 환경변수가 없습니다")
    data = fetch(API_URL, {"crtfcKey": key, "dataType": "json", "searchCnt": count})
    items = data.get("jsonArray", []) if isinstance(data, dict) else data
    if isinstance(data, dict) and not items and data.get("reqErr"):
        raise RuntimeError(f"API 오류: {data.get('reqErr')}")
    return [to_notice(it) for it in items]


# ---------------------------------------------------------------------------
# 키 없이: 지원사업 공고 목록 페이지
# ---------------------------------------------------------------------------
WEB_LIST_URL = f"{SITE}/sii/siia/selectSIIA200View.do"
WEB_PAGE_SIZE = 15  # 한 페이지 15건 고정
WEB_MAX_PAGES = 100  # 진행 중 공고가 1,000건 남짓이라 넉넉히
_PERIOD = re.compile(r"\d{4}[-.]\d{2}[-.]\d{2}|상시|예산|소진|마감시")


def parse_web(html: str) -> list[Notice]:
    """목록 표의 각 행에서 공고를 읽습니다. 칸 순서가 조금 바뀌어도 읽히도록 내용으로 칸을 찾습니다.

    보통 칸 순서: 번호 | 지원분야 | 지원사업명 | 신청기간 | 소관부처 | 사업수행기관 | 등록일 | 조회수
    """
    out = []
    for row in re.findall(r"<tr[^>]*>.*?</tr>", html, re.S):
        link = re.search(r'<a[^>]+href\s*=\s*"([^"]*pblancId=[^"]+)"[^>]*>(.*?)</a>', row, re.S)
        if not link:
            continue
        cells_raw = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        cells = [clean_text(c) for c in cells_raw]
        ti = next((i for i, c in enumerate(cells_raw) if "pblancId=" in c), 0)
        pi = next((i for i in range(ti + 1, len(cells)) if _PERIOD.search(cells[i])), None)
        period = cells[pi] if pi is not None else ""
        after = cells[pi + 1:pi + 3] if pi is not None else []
        orgs = [c for c in after if c and not re.fullmatch(r"[\d,.-]+", c)]
        reg = next((c for c in (cells[pi + 1:] if pi is not None else []) if re.fullmatch(r"\d{4}[-.]\d{2}[-.]\d{2}", c)), "")
        category = cells[ti - 1] if ti >= 1 and not cells[ti - 1].isdigit() else ""
        href = clean_text(link.group(1))
        if not href.startswith("http"):
            href = SITE + (href if href.startswith("/") else "/sii/siia/" + href)
        pid = re.search(r"pblancId=([\w-]+)", href)
        out.append(Notice(
            source=SOURCE,
            title=clean_text(link.group(2)),
            url=href,
            org=" / ".join(dict.fromkeys(orgs)),
            budget_text="공고문 참조",
            deadline=None if re.search(r"상시|소진", period) else last_date_in(period),
            deadline_text=period or "공고문 참조",
            summary=f"지원분야: {category}" if category else "공고문 참조",
            target="공고문 참조",
            posted=parse_posted(reg)[0],
            extra={"category": category, "pblanc_id": pid.group(1) if pid else href},
        ))
    return out


def _default_fetch():
    session = WebSession()
    session.retries = 3

    def fetch(url, params):
        return session.get(f"{url}?{urllib.parse.urlencode(params)}", timeout=40)
    return fetch


def collect_web(fetch=None, pause: float = 1.0, **_) -> list[Notice]:
    """진행 중 공고를 최신순으로 페이지마다 읽습니다.

    중간 페이지에서 연결이 끊기면(다시 시도 후에도) 그때까지 받은 공고를 돌려주고,
    LAST_NOTE 에 '일부만 수집'이라고 남깁니다. 첫 페이지부터 실패하면 오류를 냅니다.
    """
    global LAST_NOTE
    LAST_NOTE = ""
    fetch = fetch or _default_fetch()
    seen: dict[str, Notice] = {}
    for page in range(1, WEB_MAX_PAGES + 1):
        if page > 1 and pause:
            time.sleep(pause)  # 사이트에 부담을 덜 주도록 잠깐 쉼
        try:
            html = fetch(WEB_LIST_URL, {"schEndAt": "N", "cpage": page})
        except OSError as e:  # 연결 끊김·시간 초과 등
            if not seen:
                raise RuntimeError("기업마당 접속 실패. 해외 접속 차단일 수 있으니 국내 PC에서 실행해 주세요") from e
            LAST_NOTE = f"{page - 1}페이지까지만 수집, 이후 접속 끊김"
            break
        rows = parse_web(html)
        new = [n for n in rows if n.extra["pblanc_id"] not in seen]
        if not new:
            break
        for n in new:
            seen[n.extra["pblanc_id"]] = n
        if len(rows) < WEB_PAGE_SIZE:  # 마지막 페이지 (없는 페이지를 요청하면 사이트가 연결을 끊음)
            break
    if not seen:
        raise RuntimeError("기업마당 목록에서 공고를 찾지 못했습니다(사이트 구조 변경 또는 접속 차단 가능)")
    return list(seen.values())


def collect(**opts) -> list[Notice]:
    if os.environ.get("BIZINFO_API_KEY"):
        return collect_api(**opts)
    return collect_web(**opts)
