"""나라장터 용역 입찰공고. 공고명을 'AI', 'AX'로 각각 검색합니다.

두 가지 방식이 있습니다.
- 키 없이(기본): 나라장터 '입찰공고목록' 화면이 쓰는 목록 요청을 그대로 보냅니다.
- API: DATA_GO_KR_API_KEY 환경변수가 있으면 공공데이터포털 '조달청_나라장터 입찰공고정보서비스'를 씁니다.
  (G2B_API_BASE 로 서비스 주소를 덮어쓸 수 있습니다.)
"""
from __future__ import annotations

import html
import os
import re
from datetime import datetime, timedelta

from .. import config
from ..models import Notice
from ..util import WebSession, check_data_go_kr_error, clean_text, http_get_json, parse_date, parse_krw, parse_posted

SOURCE = "g2b"
DEFAULT_BASE = "https://apis.data.go.kr/1230000/ad/BidPublicInfoService"
OPERATION = "getBidPblancListInfoServcPPSSrch"  # 용역 공고 조건검색
PAGE_SIZE = 100


def _items(data) -> tuple[list[dict], int]:
    check_data_go_kr_error(data)
    body = data.get("response", {}).get("body", {})
    items = body.get("items") or []
    if isinstance(items, dict):  # {"item": [...]} 또는 {"item": {...}}
        items = items.get("item", [])
    if isinstance(items, dict):
        items = [items]
    return items, int(body.get("totalCount") or 0)


def _org(it: dict) -> str:
    """수요기관(실제 발주부서)을 앞에, 공고기관이 다르면 뒤에 붙입니다."""
    names = [clean_text(it.get("dminsttNm")), clean_text(it.get("ntceInsttNm"))]
    return " / ".join(dict.fromkeys(n for n in names if n))


def to_notice(it: dict) -> Notice:
    budget = parse_krw(it.get("asignBdgtAmt")) or parse_krw(it.get("presmptPrce"))
    no = it.get("bidNtceNo", "")
    url = it.get("bidNtceDtlUrl") or it.get("bidNtceUrl") or ""
    if not url and no:
        url = f"https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo={no}&bidPbancOrd={it.get('bidNtceOrd', '000')}"
    task = clean_text(it.get("pubPrcrmntClsfcNm") or it.get("srvceDivNm"))
    return Notice(
        source=SOURCE,
        title=clean_text(it.get("bidNtceNm")),
        url=url,
        org=_org(it),
        budget=budget,
        deadline=parse_date(it.get("bidClseDt")),
        deadline_text=clean_text(it.get("bidClseDt")),
        summary=f"용역 분류: {task}" if task else "공고문 참조",
        target="입찰참가자격 공고문 참조",
        region=clean_text(it.get("prtcptPsblRgnNm") or ""),
        extra={"bid_no": f"{no}-{it.get('bidNtceOrd', '')}"},
    )


def collect_api(days: int = 30, now: datetime | None = None, fetch=http_get_json) -> list[Notice]:
    key = os.environ.get("DATA_GO_KR_API_KEY")
    if not key:
        raise RuntimeError("DATA_GO_KR_API_KEY 환경변수가 없습니다")
    base = os.environ.get("G2B_API_BASE", DEFAULT_BASE).rstrip("/")
    now = now or datetime.now()
    start = now - timedelta(days=days)
    notices: dict[str, Notice] = {}
    for kw in config.G2B_KEYWORDS:
        page = 1
        while True:
            data = fetch(f"{base}/{OPERATION}", {
                "serviceKey": key, "type": "json", "numOfRows": PAGE_SIZE, "pageNo": page,
                "inqryDiv": 1, "inqryBgnDt": start.strftime("%Y%m%d0000"),
                "inqryEndDt": now.strftime("%Y%m%d2359"), "bidNtceNm": kw,
            })
            items, total = _items(data)
            for it in items:
                n = to_notice(it)
                n.extra["keyword"] = kw
                # 같은 공고의 정정공고(차수)가 여러 개면 마지막 것만 남깁니다.
                notices[it.get("bidNtceNo") or n.title] = n
            if not items or page * PAGE_SIZE >= total:
                break
            page += 1
    return list(notices.values())


# ---------------------------------------------------------------------------
# 키 없이: 나라장터 화면의 목록 요청
# ---------------------------------------------------------------------------
SITE = "https://www.g2b.go.kr"
WEB_LIST_URL = f"{SITE}/pn/pnp/pnpe/BidPbac/selectBidPbacScrollTypeList.do"
WEB_PAGE_SIZE = 100
WEB_MAX_PAGES = 10
WEB_HEADERS = {
    "Referer": f"{SITE}/",
    "menu-info": '{"menuNo":"01175","menuCangVal":"PNPE001_01","bsneClsfCd":"%EC%97%85130026","scrnNo":"00941"}',
}


def web_payload(keyword: str, start: datetime, end: datetime, page: int) -> dict:
    """입찰공고목록 화면의 검색 조건과 같은 값입니다. 업무구분은 전체로 받고, 용역만 나중에 고릅니다."""
    first = (page - 1) * WEB_PAGE_SIZE + 1
    blank = dict.fromkeys([
        "untyBidPbancNo", "bidPbancNo", "bidPbancOrd", "prcmBsneUntyNoOrd", "pbancPstgDt", "ldocNoVal",
        "bidPrspPrce", "ctrtDmndRcptNo", "dmstcOvrsSeCd", "ctrtTyCd", "bidCtrtMthdCd", "scsbdMthdCd",
        "minBidPrspPrce", "maxBidPrspPrce", "untyGrpGb", "dmstNm", "pbancPicNm", "odnLmtLgdngCd",
        "odnLmtLgdngNm", "intpCd", "intpNm", "dtlsPrnmNo", "dtlsPrnmNm", "slprRcptDdlnYn", "lcrtTyCd",
        "isMas", "isElpdt", "oderInstUntyGrpNo", "instSearchRangeYn", "esdacYn", "brcoOrgnCd",
        "deptOrgnCd", "isShop", "cangParmVal", "currentPage"], "")
    return {"dlBidPbancLstM": {
        **blank,
        "prcmBsneSeCd": "0000 조070001 조070002 조070003 조070004 조070005 민079999",
        "bidPbancNm": keyword,
        "pbancKndCd": "공440002",
        "fromBidDt": start.strftime("%Y%m%d"), "toBidDt": end.strftime("%Y%m%d"),
        "bsneAllYn": "Y", "frcpYn": "Y", "rsrvYn": "Y", "laseYn": "Y",
        "infoSysCd": "정010029", "contxtSeCd": "콘010006", "bidDateType": "R", "srchTy": "0",
        "recordCountPerPage": str(WEB_PAGE_SIZE), "startIndex": first, "endIndex": first + WEB_PAGE_SIZE - 1,
    }}


def web_to_notice(it: dict) -> Notice:
    posted = html.unescape(it.get("pbancPstgDt") or "")
    # 예: "2026/12/15 16:00<br/>(2026/12/23 10:00)" → 괄호 안이 입찰마감일시, "(-)"면 없음
    m = re.search(r"\((\d{4}/\d{2}/\d{2} \d{2}:\d{2})\)", posted)
    # 공고 화면 주소에는 입찰공고번호(bidPbancUntyNo, 예: R26BK...)를 씁니다. untyBidPbancNo(R26BM...)는 열리지 않습니다.
    no = it.get("bidPbancUntyNo") or it.get("untyBidPbancNo", "")
    ord_ = it.get("bidPbancUntyOrd") or it.get("untyBidPbancOrd", "000")
    url = it.get("linkInstPbancLnkUrl") or f"{SITE}/link/PNPE027_01/single/?bidPbancNo={no}&bidPbancOrd={ord_}"
    names = [clean_text(it.get("dmstNm")), clean_text(it.get("oderInstUntyGrpNm"))]
    kind = clean_text(it.get("prcmBsneSeCdNm"))
    method = clean_text(it.get("scsbdMthdNm"))
    posted_at, has_time = parse_posted(posted.split("<br")[0])
    return Notice(
        source=SOURCE,
        title=clean_text(it.get("bidPbancNm")),
        url=url,
        org=" / ".join(dict.fromkeys(n for n in names if n)),
        budget=parse_krw(it.get("alotBgtAmt")) or parse_krw(it.get("prspPrce")),
        budget_text="공고문 참조",
        deadline=parse_date(m.group(1)) if m else None,
        deadline_text=m.group(1) if m else "공고문 확인 필요",
        summary=" / ".join(x for x in [kind, method] if x) or "공고문 참조",
        target="입찰참가자격 공고문 참조",
        posted=posted_at,
        posted_has_time=has_time,
        extra={"bid_no": f"{no}-{ord_}", "kind": kind},
    )


def collect_web(days: int = 30, now: datetime | None = None, session=None) -> list[Notice]:
    now = now or datetime.now()
    start = now - timedelta(days=days)
    s = session or WebSession()
    s.get(f"{SITE}/")  # 첫 화면을 한 번 열어 쿠키를 받아야 목록 요청이 허용됩니다.
    notices: dict[str, Notice] = {}
    for kw in config.G2B_KEYWORDS:
        for page in range(1, WEB_MAX_PAGES + 1):
            data = s.post_json(WEB_LIST_URL, web_payload(kw, start, now, page), headers=WEB_HEADERS)
            if str(data.get("ErrorCode", "0")) != "0":
                raise RuntimeError(f"나라장터 오류: {data.get('ErrorMsg')}")
            rows = data.get("result") or []
            for it in rows:
                if "용역" not in (it.get("prcmBsneSeCdNm") or ""):
                    continue  # 물품·공사 등은 제외
                n = web_to_notice(it)
                n.extra["keyword"] = kw
                notices[it.get("untyBidPbancNo") or n.title] = n
            if len(rows) < WEB_PAGE_SIZE:
                break
    return list(notices.values())


DETAIL_URL = f"{SITE}/pn/pnp/pnpe/ItemBidPbac/selectItemAnncMngV.do"


def _plain(value) -> str:
    """공고 화면의 HTML 조각을 글자만 남깁니다."""
    text = html.unescape(html.unescape(str(value or "")))
    text = re.sub(r"<br\s*/?>", " ", text)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\s+", " ", text).strip()


def limits_from_detail(d: dict) -> list[str]:
    """공고 상세의 '투찰제한' 항목 중 실제로 제한이 걸린 것만 한 줄씩 돌려줍니다."""
    m = d.get("dmItemMap") or {}
    out = []
    if m.get("rgnLmtYn") == "Y":
        regions = [_plain(x.get("bidLmtUntyNm")) for x in d.get("dmItemLmtList1") or []]
        region = ", ".join(r for r in regions if r) or _plain(m.get("rgnLmtCn")).strip("[] ")
        out.append(f"투찰제한(지역) : {region or '공고서 참조'} (본사 소재지 기준)")
    if m.get("lcnsLmtYn") == "Y":
        out.append(f"투찰제한(업종) : {_plain(m.get('intpLmtCn')) or '공고서 참조'}")
    if m.get("prfmncLmtYn") == "Y":
        out.append("투찰제한(실적) : 실적 제한 있음 (공고서 참조)")
    return out


def add_bid_limits(notices, session=None, pause: float = 0.3, budget_seconds: float = 240) -> int:
    """나라장터 공고의 투찰제한(지역·업종·실적)을 상세 화면에서 읽어 n.extra['bid_limits'] 에 넣습니다.

    보여줄 공고(적합도 높은 공고 등)에만 씁니다. 실패한 공고는 건너뜁니다. 읽은 공고 수를 돌려줍니다.
    """
    import time
    targets = [n for n in notices if n.source == SOURCE and "bidPbancNo=" in n.url]
    if not targets:
        return 0
    s = session or WebSession()
    s.retries = 2  # 끊긴 요청은 한 번만 다시 시도하고 넘어갑니다.
    done, start = 0, time.monotonic()
    try:
        s.get(f"{SITE}/")
    except Exception:
        return 0
    for n in targets:
        if time.monotonic() - start > budget_seconds:
            break  # 너무 오래 걸리면 나머지는 건너뜁니다(보고서는 그대로 만듦).
        m = re.search(r"bidPbancNo=(\w+)&bidPbancOrd=(\d+)", n.url)
        if not m:
            continue
        try:
            d = s.post_json(DETAIL_URL, {"dmItemMap": {"bidPbancNo": m[1], "bidPbancOrd": m[2]}},
                            headers=WEB_HEADERS, timeout=20)
        except Exception:
            continue
        if str(d.get("ErrorCode", "0")) != "0":
            continue
        n.extra["bid_limits"] = limits_from_detail(d)
        if (d.get("dmItemMap") or {}).get("rgnLmtYn") == "Y":
            n.extra["bid_regions"] = [_plain(x.get("bidLmtUntyNm")) for x in d.get("dmItemLmtList1") or []
                                      if x.get("bidLmtUntyNm")]
        done += 1
        time.sleep(pause)
    return done


def collect(days: int = 30, now: datetime | None = None, **_) -> list[Notice]:
    if os.environ.get("DATA_GO_KR_API_KEY"):
        return collect_api(days=days, now=now)
    return collect_web(days=days, now=now)
