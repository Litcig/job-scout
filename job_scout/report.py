"""보고서 글 만들기."""
from __future__ import annotations

from datetime import datetime

from . import config
from .models import Notice
from .util import format_krw

SITE_NAMES = dict(config.SITES)


def _sort_key(n: Notice):
    # 교육 관련 용역을 먼저, 그다음 마감이 가까운 순서(마감 미정은 뒤로)
    return ("교육" not in n.flags, n.deadline or datetime.max)


def _deadline(n: Notice) -> str:
    if n.deadline:
        s = n.deadline.strftime("%Y-%m-%d")
        if n.deadline.hour or n.deadline.minute:
            if (n.deadline.hour, n.deadline.minute) != (23, 59):
                s += n.deadline.strftime(" %H:%M")
        return s
    return n.deadline_text or "미정(공고문 참조)"


def _count_line(i: int, key: str, name: str, kept, status, notes) -> str:
    if status.get(key):
        return f"{i}. {name} - 미수집 ({status[key]})"
    count = sum(1 for n in kept if n.source == key)
    line = f"{i}. {name} - {f'{count}개' if count else '없음'}"
    return line + (f" ({notes[key]})" if notes and notes.get(key) else "")


def build(kept: list[Notice], status: dict[str, str], now: datetime | None = None, notes=None) -> str:
    """status: 사이트 key -> '' (정상 수집) 또는 수집하지 못한 이유."""
    now = now or datetime.now()
    lines = [f"◎ 공고리서치 현황_{now:%y%m%d}"]
    for i, (key, name) in enumerate(config.SITES, 1):
        lines.append(_count_line(i, key, name, kept, status, notes))

    for field_name in config.FIELD_ORDER:
        group = sorted((n for n in kept if n.field_name == field_name), key=_sort_key)
        if not group:
            continue
        lines += ["", f"■ {field_name} ({len(group)}건)"]
        for i, n in enumerate(group, 1):
            tags = "".join(f" [{f}]" for f in n.flags)
            lines += [
                "",
                f"{i}) {n.title}{tags}",
                f"  - 출처: {SITE_NAMES.get(n.source, n.source)}",
                f"  - 발주부서: {n.org or '공고문 참조'}",
                f"  - 예산: {format_krw(n.budget) or '미표기 (공고문 참조)'}",
                f"  - 마감일: {_deadline(n)}",
                f"  - 핵심과업: {n.summary or '공고문 참조'}",
                f"  - 신청대상: {n.target or '공고문 참조'}",
                f"  - 공고 링크: {n.url or '-'}",
            ]
    if not kept:
        lines += ["", "조건에 맞는 공고가 없습니다."]
    return "\n".join(lines) + "\n"


def build_markdown(kept: list[Notice], status: dict[str, str], now: datetime | None = None, notes=None) -> str:
    """GitHub에서 보기 좋은 보고서(공고 링크를 누를 수 있음)."""
    now = now or datetime.now()
    lines = [f"# ◎ 공고리서치 현황_{now:%y%m%d}", "", f"_마지막 업데이트: {now:%Y-%m-%d %H:%M}_", ""]
    for i, (key, name) in enumerate(config.SITES, 1):
        lines.append(_count_line(i, key, name, kept, status, notes))

    for field_name in config.FIELD_ORDER:
        group = sorted((n for n in kept if n.field_name == field_name), key=_sort_key)
        if not group:
            continue
        lines += ["", "---", "", f"## ■ {field_name} ({len(group)}건)"]
        for i, n in enumerate(group, 1):
            tags = " ".join(f"`{f}`" for f in n.flags)
            title = n.title.replace("[", "［").replace("]", "］")  # 마크다운 링크 기호와 겹치지 않게
            lines += [
                "",
                f"### {i}) {title} {tags}".rstrip(),
                f"- **출처**: {SITE_NAMES.get(n.source, n.source)}",
                f"- **발주부서**: {n.org or '공고문 참조'}",
                f"- **예산**: {format_krw(n.budget) or '미표기 (공고문 참조)'}",
                f"- **마감일**: {_deadline(n)}",
                f"- **핵심과업**: {n.summary or '공고문 참조'}",
                f"- **신청대상**: {n.target or '공고문 참조'}",
                f"- **공고 링크**: [공고 바로가기]({n.url})" if n.url else "- **공고 링크**: -",
            ]
    if not kept:
        lines += ["", "조건에 맞는 공고가 없습니다."]
    return "\n".join(lines) + "\n"
