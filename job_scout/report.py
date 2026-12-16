"""보고서 글 만들기. 회사 노션 카드 「정부지원사업 & 용역 서칭」의 템플릿 3종과 같은 모양입니다."""
from __future__ import annotations

from datetime import datetime

from . import config
from .models import Notice
from .util import format_krw

SITE_NAMES = dict(config.SITES)
WEEKDAYS = "월화수목금토일"

# 노션 템플릿 3종: (제목, 사이트들, 링크 줄 표시, 신청대상 줄 표시, 핵심과업 빈칸 안내)
GROUPS = [
    ("나라장터", ["g2b"], True, False, "과업지시서 확인 필요"),
    ("지원사업", ["bizinfo", "kstartup"], True, True, "공고문 확인 필요"),
    ("R&D", ["nipa", "smtech", "iris"], True, False, "공고문 확인 필요"),
]


def _sort_key(n: Notice):
    # 적합도 높은 순, 그다음 마감이 가까운 순(마감 미정은 뒤로)
    return (-n.fit, n.deadline or datetime.max)


def _deadline(n: Notice) -> str:
    if n.deadline:
        s = n.deadline.strftime("%Y-%m-%d")
        if (n.deadline.hour, n.deadline.minute) not in ((0, 0), (23, 59)):
            s += n.deadline.strftime(" %H:%M")
        return s
    return n.deadline_text or "공고문 확인 필요"


def _when(d: datetime) -> str:
    return f"{d:%m/%d}({WEEKDAYS[d.weekday()]}) {d:%H:%M}"


def _count_line(i, key, name, kept, status, notes) -> str:
    if status.get(key):
        return f"{i}. {name} - 미수집 ({status[key]})"
    high = sum(1 for n in kept if n.source == key and n.fit >= config.FIT_THRESHOLD)
    line = f"{i}. {name} - {f'{high}개' if high else '없음'}"
    return line + (f" ({notes[key]})" if notes and notes.get(key) else "")


def _special(n: Notice) -> str:
    parts = list(n.flags)
    if n.posted:
        parts.append(f"등록 {n.posted:%m/%d}")
    parts.append("적합도 " + ", ".join(n.fit_reasons))
    return " / ".join(parts)


def template_block(title: str, sites, show_link, show_target, task_hint, items, now) -> str:
    """노션 템플릿 모양의 글 한 덩어리."""
    lines = [f"◎ {title} 공고리서치_{now:%y%m%d}"]
    if not items:
        return "\n".join(lines + ["", "적합도 높은 새 공고 없음"])
    for field_name in config.FIELD_ORDER:
        group = sorted((n for n in items if n.field_name == field_name), key=_sort_key)
        if not group:
            continue
        lines += ["", f"● {field_name.replace(' 분야', '')} 분야"]
        for i, n in enumerate(group, 1):
            summary = n.summary if n.summary and n.summary != "공고문 참조" else task_hint
            lines += [
                "",
                f"{i}. {n.title}",
                f"- 발주부서 : {n.org or '공고문 확인 필요'}",
                f"- 예산 : {format_krw(n.budget) or '공고문 확인 필요'}",
                f"- 마감일 : {_deadline(n)}",
                f"- 핵심과업 : {summary}",
            ]
            if show_link:
                lines.append(f"- 링크 : {n.url}")
            if show_target:
                lines.append(f"- 신청대상 : {n.target if n.target and n.target != '공고문 참조' else '공고문 확인 필요'}")
            lines += ["", f"※ {_special(n)}"]
    return "\n".join(lines)


def _split(kept):
    high = [n for n in kept if n.fit >= config.FIT_THRESHOLD]
    low = sorted((n for n in kept if n.fit < config.FIT_THRESHOLD), key=_sort_key)
    return high, low


def _header(kept, status, now, notes, span):
    lines = [f"◎ 공고리서치 현황_{now:%y%m%d}"]
    if span:
        lines.append(f"(새 공고 기준: {_when(span[0])} ~ {_when(span[1])} 등록, 적합도 높은 공고 수)")
    for i, (key, name) in enumerate(config.SITES, 1):
        lines.append(_count_line(i, key, name, kept, status, notes))
    return lines


def _watch_line(n: Notice) -> str:
    return (f"[{SITE_NAMES.get(n.source)}] {n.title} / {n.org or '발주처 확인 필요'} / "
            f"예산 {format_krw(n.budget)} / 마감 {_deadline(n)}")


def build(kept: list[Notice], status: dict[str, str], now: datetime | None = None, notes=None,
          span: tuple[datetime, datetime] | None = None, watch: list[Notice] | None = None) -> str:
    """메신저에 그대로 붙여넣을 수 있는 글."""
    now = now or datetime.now()
    high, low = _split(kept)
    lines = _header(kept, status, now, notes, span)
    for title, sites, *opts in GROUPS:
        lines += ["", "", template_block(title, sites, *opts, [n for n in high if n.source in sites], now)]
    if watch:
        lines += ["", "", f"--- 참고: 예산 5천만 원 이하라 제외했지만 적합도 높은 공고 {len(watch)}건 (직접 확인) ---"]
        lines += [f"- {_watch_line(n)} {n.url}" for n in sorted(watch, key=_sort_key)]
    if low:
        lines += ["", "", f"--- 그 외 새 공고 {len(low)}건 (적합도 낮음) ---"]
        lines += [f"- [{SITE_NAMES.get(n.source)}] {n.title} (점수 {n.fit}) {n.url}" for n in low]
    return "\n".join(lines) + "\n"


def build_markdown(kept: list[Notice], status: dict[str, str], now: datetime | None = None, notes=None,
                   span: tuple[datetime, datetime] | None = None, watch: list[Notice] | None = None) -> str:
    """GitHub에서 보는 보고서. 템플릿 글은 복사하기 쉽게 상자 안에 넣고, 링크는 따로 누를 수 있게 둡니다."""
    now = now or datetime.now()
    high, low = _split(kept)
    head = _header(kept, status, now, notes, span)
    lines = [f"# {head[0]}", "", f"_마지막 업데이트: {now:%Y-%m-%d %H:%M}_", ""]
    lines += [h + "  " for h in head[1:]]
    for title, sites, *opts in GROUPS:
        items = [n for n in high if n.source in sites]
        lines += ["", "---", "", f"## {title} ({len(items)}건)", "", "```text",
                  template_block(title, sites, *opts, items, now), "```"]
        if items:
            lines.append("")
            lines += [f"- [{n.title.replace('[', '［').replace(']', '］')}]({n.url})" for n in sorted(items, key=_sort_key)]
    if watch:
        lines += ["", "---", "", f"## 참고: 예산 5천만 원 이하 ({len(watch)}건)", "",
                  "_예산 기준으로 제외했지만 적합도가 높은 공고입니다. 노션 자동 정리에는 넣지 않으니 직접 확인해 주세요._", ""]
        lines += [f"- [{n.title.replace('[', '［').replace(']', '］')}]({n.url}) · {SITE_NAMES.get(n.source)} · "
                  f"{n.org or '발주처 확인 필요'} · 예산 {format_krw(n.budget)} · 마감 {_deadline(n)}"
                  for n in sorted(watch, key=_sort_key)]
    if low:
        lines += ["", "---", "", "<details>", f"<summary>그 외 새 공고 {len(low)}건 (적합도 낮음, 눌러서 펼치기)</summary>", ""]
        lines += [f"- {SITE_NAMES.get(n.source)} · 점수 {n.fit} · [{n.title.replace('[', '［').replace(']', '］')}]({n.url})"
                  for n in low]
        lines += ["", "</details>"]
    return "\n".join(lines) + "\n"


def to_json(kept: list[Notice], now: datetime, span) -> list[dict]:
    """자동 정리(클로드)가 읽는 목록: 적합도 높은 새 공고."""
    high, _ = _split(kept)
    return [{
        "site": SITE_NAMES.get(n.source), "source": n.source, "title": n.title, "url": n.url,
        "org": n.org, "budget": format_krw(n.budget), "deadline": _deadline(n),
        "posted": n.posted.isoformat() if n.posted else None, "field": n.field_name,
        "fit": n.fit, "fit_reasons": n.fit_reasons, "flags": n.flags,
        "group": next(t for t, sites, *_ in GROUPS if n.source in sites),
    } for n in sorted(high, key=_sort_key)]
