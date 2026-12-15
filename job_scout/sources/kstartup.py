"""K-스타트업 사업공고 (공공데이터포털: 창업진흥원_K-Startup 조회서비스).

환경변수
- DATA_GO_KR_API_KEY : 공공데이터포털 일반 인증키(Decoding 키). 이 서비스도 활용신청이 따로 필요합니다.
"""
from __future__ import annotations

import os

from ..models import Notice
from ..util import check_data_go_kr_error, clean_text, http_get_json, parse_date

SOURCE = "kstartup"
API_URL = "https://apis.data.go.kr/B552735/kisedKstartupService01/getAnnouncementInformation01"
PAGE_SIZE = 100
MAX_PAGES = 20


def to_notice(it: dict) -> Notice:
    end = it.get("pbanc_rcpt_end_dt")
    begin = it.get("pbanc_rcpt_bgng_dt")
    org = clean_text(it.get("pbanc_ntrp_nm")) or clean_text(it.get("sprv_inst"))
    url = it.get("detl_pg_url") or ""
    if not url and it.get("pbanc_sn"):
        url = f"https://www.k-startup.go.kr/web/contents/bizpbanc-ongoing.do?schM=view&pbancSn={it['pbanc_sn']}"
    return Notice(
        source=SOURCE,
        title=clean_text(it.get("biz_pbanc_nm") or it.get("intg_pbanc_biz_nm")),
        url=url,
        org=org,
        budget_text="공고문 참조",
        deadline=parse_date(end),
        deadline_text=f"{begin or ''} ~ {end or ''}".strip(" ~"),
        summary=clean_text(it.get("pbanc_ctnt"), limit=200),
        target=clean_text(it.get("aply_trgt_ctnt") or it.get("aply_trgt"), limit=150),
        region=clean_text(it.get("supt_regin")),
        extra={"category": clean_text(it.get("supt_biz_clsfc"))},
    )


def collect(fetch=http_get_json, **_) -> list[Notice]:
    key = os.environ.get("DATA_GO_KR_API_KEY")
    if not key:
        raise RuntimeError("DATA_GO_KR_API_KEY 환경변수가 없습니다")
    out: list[Notice] = []
    for page in range(1, MAX_PAGES + 1):
        data = fetch(API_URL, {
            "serviceKey": key, "page": page, "perPage": PAGE_SIZE, "returnType": "json",
            "cond[rcrt_prgs_yn::EQ]": "Y",  # 모집 진행 중인 공고만
        })
        check_data_go_kr_error(data)
        items = data.get("data", [])
        out.extend(to_notice(it) for it in items)
        if len(items) < PAGE_SIZE or page * PAGE_SIZE >= int(data.get("totalCount") or 0):
            break
    return out
