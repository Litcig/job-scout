"""SMTECH 중소기업 R&D 사업공고 (공식 API 없음: R&D 사업공고 게시판 목록을 읽습니다).

R&D 일정 확인용입니다. '접수중'·'접수예정' 공고만 남깁니다.
"""
from __future__ import annotations

import re

from ..models import Notice
from ..util import clean_text, http_text, last_date_in, parse_posted

SOURCE = "smtech"
SITE = "https://www.smtech.go.kr"
LIST_URL = f"{SITE}/front/ifg/no/notice02_list.do"
MAX_PAGES = 5
OPEN_STATES = ("접수중", "접수예정", "예정")


def parse(html: str) -> tuple[list[Notice], int]:
    """(접수중·예정 공고, 그 페이지 전체 행 수)를 돌려줍니다."""
    out, total = [], 0
    for row in re.findall(r"<tr>.*?</tr>", html, re.S):
        link = re.search(r'<a href="([^"]*notice02_detail[^"]*)"[^>]*>(.*?)</a>', row, re.S)
        if not link:
            continue
        total += 1
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        status = (re.search(r'alt="([^"]+)"', cells[-1]) or [None, ""])[1] if cells else ""
        if not any(s in status for s in OPEN_STATES):
            continue
        program = clean_text(cells[2]) if len(cells) > 2 else ""
        period = clean_text(cells[4]) if len(cells) > 4 else ""
        href = clean_text(link.group(1))  # &amp; 풀기
        href = re.sub(r";jsessionid=[^?]*", "", href)
        href = re.sub(r"&(searchCondition|searchKeyword|pageIndex)=[^&]*", "", href)
        out.append(Notice(
            source=SOURCE,
            title=clean_text(link.group(2)),
            url=SITE + href,
            org="중소벤처기업부 / 중소기업기술정보진흥원(SMTECH)",
            budget_text="공고문 참조",
            deadline=None if "상시" in period else last_date_in(period),
            deadline_text=period,
            summary=f"R&D 사업: {program} ({status})" if program else f"R&D 공고 ({status})",
            target="공고문 참조",
            posted=parse_posted(clean_text(cells[5]) if len(cells) > 5 else "")[0],
            extra={"category": f"R&D {program}", "status": status},
        ))
    return out, total


def collect(fetch=http_text, **_) -> list[Notice]:
    out: list[Notice] = []
    for page in range(1, MAX_PAGES + 1):
        notices, rows = parse(fetch(LIST_URL, {"pageIndex": page}))
        out.extend(notices)
        if rows == 0:
            break
    return out
