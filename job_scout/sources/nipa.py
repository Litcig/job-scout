"""NIPA 사업공고 (공식 API 없음: 사업공고 게시판 목록 페이지를 읽습니다).

키워드 없이 전체를 보고, 접수가 끝난 공고는 건너뜁니다.
"""
from __future__ import annotations

import re

from ..models import Notice
from ..util import clean_text, http_text, last_date_in, parse_posted

SOURCE = "nipa"
SITE = "https://www.nipa.kr"
LIST_URL = f"{SITE}/home/2-2"
MAX_PAGES = 6  # 한 페이지 10건, 최신순(약 반년치)


def parse(html: str) -> tuple[list[Notice], int]:
    """(진행 중 공고, 그 페이지 전체 행 수)를 돌려줍니다."""
    tbody = re.search(r"<tbody.*?</tbody>", html, re.S)
    rows = re.findall(r"<tr.*?</tr>", tbody.group(0) if tbody else html, re.S)
    out = []
    for row in rows:
        link = re.search(r'<a href="(/home/2-2/\d+)"[^>]*>(.*?)</a>', row, re.S)
        if not link:
            continue
        status = clean_text((re.search(r'class="point[^"]*">(.*?)</div>', row, re.S) or [None, ""])[1])
        if "종료" in status:
            continue
        program = clean_text((re.search(r'class="box[^"]*">(.*?)</span>', row, re.S) or [None, ""])[1])
        period = clean_text((re.search(r"신청기간\s*:\s*(.*?)</span>", row, re.S) or [None, ""])[1])
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        reg = clean_text(cells[-1]) if cells else ""
        title = clean_text(re.sub(r"<!--.*?-->", "", link.group(2), flags=re.S))
        out.append(Notice(
            source=SOURCE,
            title=title,
            url=SITE + link.group(1),
            org="정보통신산업진흥원(NIPA)",
            budget_text="공고문 참조",
            deadline=None if "상시" in status else last_date_in(period),
            deadline_text=period or status,
            summary=f"사업: {program}" if program else "공고문 참조",
            target="공고문 참조",
            posted=parse_posted(reg)[0],
            extra={"category": program, "status": status},
        ))
    return out, len(rows)


def collect(fetch=http_text, **_) -> list[Notice]:
    out: list[Notice] = []
    for page in range(1, MAX_PAGES + 1):
        notices, rows = parse(fetch(LIST_URL, {"curPage": page}))
        out.extend(notices)
        # 상시 모집 공고는 뒤 페이지에 있을 수 있어서, 빈 페이지가 나올 때까지 MAX_PAGES 만큼 봅니다.
        if rows == 0:
            break
    return out
