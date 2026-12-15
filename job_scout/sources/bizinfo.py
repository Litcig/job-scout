"""기업마당 지원사업 공고 (기업마당 지원사업정보 API).

환경변수
- BIZINFO_API_KEY : 기업마당 API 인증키(crtfcKey). bizinfo.go.kr > 활용정보 > 정책정보 개방에서 신청
"""
from __future__ import annotations

import os

from ..models import Notice
from ..util import clean_text, http_get_json, last_date_in

SOURCE = "bizinfo"
API_URL = "https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do"
SITE = "https://www.bizinfo.go.kr"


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


def collect(count: int = 500, fetch=http_get_json, **_) -> list[Notice]:
    key = os.environ.get("BIZINFO_API_KEY")
    if not key:
        raise RuntimeError("BIZINFO_API_KEY 환경변수가 없습니다")
    data = fetch(API_URL, {"crtfcKey": key, "dataType": "json", "searchCnt": count})
    items = data.get("jsonArray", []) if isinstance(data, dict) else data
    if isinstance(data, dict) and not items and data.get("reqErr"):
        raise RuntimeError(f"API 오류: {data.get('reqErr')}")
    return [to_notice(it) for it in items]
