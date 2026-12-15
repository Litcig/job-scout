"""나라장터 용역 입찰공고 (공공데이터포털: 조달청_나라장터 입찰공고정보서비스).

환경변수
- DATA_GO_KR_API_KEY : 공공데이터포털 일반 인증키(Decoding 키)
- G2B_API_BASE       : (선택) 서비스 주소가 바뀌었을 때 덮어쓰기
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta

from .. import config
from ..models import Notice
from ..util import check_data_go_kr_error, clean_text, http_get_json, parse_date, parse_krw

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


def collect(days: int = 30, now: datetime | None = None, fetch=http_get_json) -> list[Notice]:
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
