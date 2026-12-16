"""K-스타트업 사업공고 (모집중인 공고).

- 키 없이(기본): K-스타트업 '사업공고 > 모집중' 목록 페이지를 읽습니다.
- API: DATA_GO_KR_API_KEY 환경변수가 있으면 공공데이터포털 '창업진흥원_K-Startup 조회서비스'를 씁니다.
"""
from __future__ import annotations

import os
import re

from ..models import Notice
from ..util import check_data_go_kr_error, clean_text, http_get_json, http_text, parse_date, parse_posted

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


def collect_api(fetch=http_get_json, **_) -> list[Notice]:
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


# ---------------------------------------------------------------------------
# 키 없이: 모집중 공고 목록 페이지
# ---------------------------------------------------------------------------
WEB_LIST_URL = "https://www.k-startup.go.kr/web/contents/bizpbanc-ongoing.do"
WEB_MAX_PAGES = 30


def parse_web(html: str) -> list[Notice]:
    out = []
    for li in re.findall(r'<div class="inner">.*?</li>', html, re.S):
        sn = re.search(r"go_view\((\d+)\)", li)
        title = re.search(r'<p class="tit">(.*?)</p>', li, re.S)
        if not sn or not title:
            continue
        flags = [clean_text(x) for x in re.findall(r'<span class="flag[^"]*">(.*?)</span>', li, re.S)]
        info = [clean_text(x) for x in re.findall(r'<span class="list">(.*?)</span>', li, re.S)]

        def pick(label):
            return next((x.replace(label, "").strip() for x in info if x.startswith(label)), "")

        plain = [x for x in info if not re.match(r"(등록일자|시작일자|마감일자|조회)", x)]
        end, begin = pick("마감일자"), pick("시작일자")
        category = next((f for f in flags if f not in ("공공", "민간") and not f.startswith("D-")), "")
        out.append(Notice(
            source=SOURCE,
            title=clean_text(title.group(1)),
            url=f"{WEB_LIST_URL}?schM=view&pbancSn={sn.group(1)}",
            org=plain[1] if len(plain) > 1 else "",
            budget_text="공고문 참조",
            deadline=parse_date(end),
            deadline_text=f"{begin} ~ {end}".strip(" ~"),
            summary=" / ".join(x for x in [category, plain[0] if plain else ""] if x) or "공고문 참조",
            target="공고문 참조",
            posted=parse_posted(pick("등록일자"))[0],
            extra={"category": category, "pbanc_sn": sn.group(1)},
        ))
    return out


def collect_web(fetch=http_text, **_) -> list[Notice]:
    seen: dict[str, Notice] = {}
    for page in range(1, WEB_MAX_PAGES + 1):
        new = [n for n in parse_web(fetch(WEB_LIST_URL, {"page": page})) if n.extra["pbanc_sn"] not in seen]
        if not new:  # 상단 고정 공지만 반복되면 끝
            break
        for n in new:
            seen[n.extra["pbanc_sn"]] = n
    return list(seen.values())


def collect(**opts) -> list[Notice]:
    if os.environ.get("DATA_GO_KR_API_KEY"):
        return collect_api(**opts)
    return collect_web(**opts)
