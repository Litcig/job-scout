"""IRIS 범부처 사업공고 (공식 API 없음: 사업공고 화면이 쓰는 목록 데이터 요청을 그대로 보냅니다).

키워드 없이 '접수중'과 '접수예정' 공고를 모두 봅니다.
"""
from __future__ import annotations

import json

from ..models import Notice
from ..util import clean_text, http_text, parse_date, parse_posted

SOURCE = "iris"
SITE = "https://www.iris.go.kr"
LIST_URL = f"{SITE}/contents/retrieveBsnsAncmBtinSituList.do"
VIEW_URL = f"{SITE}/contents/retrieveBsnsAncmView.do"
STATES = ["ancmIng", "ancmPre"]  # 접수중, 접수예정
MAX_PAGES = 20


def to_notice(it: dict, state: str) -> Notice:
    begin, end = it.get("rcveStrDe", ""), it.get("rcveEndDe", "")
    org = " > ".join(x for x in [clean_text(it.get("blngGovdSeNm")), clean_text(it.get("sorgnNm"))] if x)
    return Notice(
        source=SOURCE,
        title=clean_text(it.get("ancmTl")),
        url=f"{VIEW_URL}?ancmId={it.get('ancmId', '')}&ancmPrg={state}",
        org=org,
        budget_text="공고문 참조",
        deadline=parse_date(end),
        deadline_text=f"{begin} ~ {end}".strip(" ~"),
        summary=" / ".join(x for x in [
            clean_text(it.get("rcveSttSeNmLst")), clean_text(it.get("pbofrTpSeNmLst")),
            f"공고번호 {it['ancmNo']}" if it.get("ancmNo") else "",
        ] if x) or "공고문 참조",
        target="공고문 참조",
        posted=parse_posted(it.get("ancmDe"))[0],
        extra={"ancm_id": it.get("ancmId", "")},
    )


def collect(fetch=http_text, **_) -> list[Notice]:
    out: dict[str, Notice] = {}
    for state in STATES:
        for page in range(1, MAX_PAGES + 1):
            raw = fetch(LIST_URL, data={"ancmPrg": state, "pageIndex": page})
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as e:
                raise RuntimeError("IRIS 응답 형식이 바뀌었습니다(JSON 아님)") from e
            for it in data.get("listBsnsAncmBtinSitu", []):
                out.setdefault(it.get("ancmId") or it.get("ancmTl"), to_notice(it, state))
            info = data.get("paginationInfo", {})
            if page >= int(info.get("totalPageCount") or 1):
                break
    return list(out.values())
