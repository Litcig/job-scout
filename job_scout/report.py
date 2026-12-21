"""보고서 글 만들기. 회사 노션 카드 「정부지원사업 & 용역 서칭」의 템플릿 3종과 같은 모양입니다."""
from __future__ import annotations

from datetime import datetime

from . import config
from .models import Notice
from .util import format_krw

SITE_NAMES = dict(config.SITES)
WEEKDAYS = "월화수목금토일"

# 노션 템플릿 3종: (제목, 사이트들, 신청대상 줄 표시, 핵심과업 빈칸 안내)
# 링크는 템플릿 글 안에 넣지 않고, 글 밖에 '바로가기'로 따로 둡니다.
GROUPS = [
    ("나라장터", ["g2b"], False, "과업지시서 확인 필요"),
    ("지원사업", ["bizinfo", "kstartup"], True, "공고문 확인 필요"),
    ("R&D", ["nipa", "smtech", "iris"], False, "공고문 확인 필요"),
]

# 분야(●)를 나누지 않고 한 목록으로 나열하는 템플릿
FLAT_GROUPS = {"지원사업"}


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


def _specials(n: Notice, now: datetime) -> list[str]:
    """※ 특이사항. '기한 짧음'(점수에는 넣지 않음)과 나라장터 투찰제한(지역·업종·실적)."""
    out = []
    if "기한 짧음" in n.flags:
        out.append(f"기한 짧음 (마감까지 {max((n.deadline.date() - now.date()).days, 0)}일)" if n.deadline else "기한 짧음")
    out += n.extra.get("bid_limits", [])
    return out


def _special(n: Notice, now: datetime) -> str:
    return " / ".join(_specials(n, now))


def _md_title(n: Notice) -> str:
    return n.title.replace("[", "［").replace("]", "］")


def template_block(title: str, sites, show_target, task_hint, items, now, own_only=False) -> str:
    """노션 템플릿 모양의 글 한 덩어리. 분야(교육·컨설팅·기타)는 늘 다 보여주고, 공고가 없으면 '없음'.
    지원사업(FLAT_GROUPS)은 분야를 나누지 않고 한 목록으로 나열합니다.

    own_only=True 면 공고 하나짜리 템플릿용으로 그 공고의 분야만 씁니다(웹페이지가 골라 복사할 때 다시 묶음).
    """
    lines = [f"◎ {title} 공고리서치_{now:%y%m%d}"]
    if title in FLAT_GROUPS:
        # 지원사업은 분야(●)를 나누지 않고 한 목록으로 나열합니다.
        sections = [(None, sorted(items, key=_sort_key))]
    else:
        sections = [(f, sorted((n for n in items if n.field_name == f), key=_sort_key)) for f in config.FIELD_ORDER]
    for field_name, group in sections:
        if not group and own_only:
            continue
        if field_name:
            lines += ["", f"● {field_name}"]
        if not group:
            lines += ["", "없음"]
        for i, n in enumerate(group, 1):
            summary = n.summary if n.summary and n.summary != "공고문 참조" else task_hint
            lines += [
                "",
                f"{i}. {n.title}",
                f"- 발주부서 : {n.org or '공고문 확인 필요'}",
                f"- 사업비 : {format_krw(n.budget) or '공고문 확인 필요'}",
                f"- 마감일 : {_deadline(n)}",
                f"- 핵심과업 : {summary}",
            ]
            if show_target:
                lines.append(f"- 신청대상 : {n.target if n.target and n.target != '공고문 참조' else '공고문 확인 필요'}")
            specials = _specials(n, now)
            if specials:
                lines.append("")
                lines += [f"※ {x}" for x in specials]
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


WATCH_TITLE = "참고: 적합도는 높지만 적합하지 않은 사유가 있는 공고"


def _watch_line(n: Notice) -> str:
    return (f"[{SITE_NAMES.get(n.source)}] {n.title} / {n.org or '발주처 확인 필요'} / "
            f"사업비 {format_krw(n.budget) or '확인 필요'} / 마감 {_deadline(n)}")


def _fit_text(n: Notice) -> str:
    return f"적합도 {n.fit}점: " + ", ".join(r.split("(")[0] for r in n.fit_reasons)


def build(kept: list[Notice], status: dict[str, str], now: datetime | None = None, notes=None,
          span: tuple[datetime, datetime] | None = None, watch: list[Notice] | None = None) -> str:
    """메신저에 그대로 붙여넣을 수 있는 글."""
    now = now or datetime.now()
    high, low = _split(kept)
    lines = _header(kept, status, now, notes, span)
    for title, sites, *opts in GROUPS:
        items = [n for n in high if n.source in sites]
        lines += ["", "", template_block(title, sites, *opts, items, now)]
        if items:
            lines += ["", "바로가기"]
            lines += [f"- {n.title}: {n.url}" for n in sorted(items, key=_sort_key)]
    if watch:
        lines += ["", "", f"--- {WATCH_TITLE} {len(watch)}건 (직접 확인) ---"]
        for n in sorted(watch, key=_sort_key):
            lines += [f"- {_watch_line(n)}", f"  사유: {n.extra.get('watch_reason', '')}", f"  바로가기: {n.url}"]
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
            lines += ["", "**바로가기**", ""]
            lines += [f"- [{_md_title(n)}]({n.url}) · {_fit_text(n)}" for n in sorted(items, key=_sort_key)]
    if watch:
        lines += ["", "---", "", f"## {WATCH_TITLE} ({len(watch)}건)", "",
                  "_노션 자동 정리에는 넣지 않으니 사유를 보고 직접 판단해 주세요._", ""]
        lines += [f"- [{_md_title(n)}]({n.url}) · {SITE_NAMES.get(n.source)} · "
                  f"{n.org or '발주처 확인 필요'} · 사업비 {format_krw(n.budget) or '확인 필요'} · 마감 {_deadline(n)}  \n"
                  f"  **사유: {n.extra.get('watch_reason', '')}**"
                  for n in sorted(watch, key=_sort_key)]
    if low:
        lines += ["", "---", "", "<details>", f"<summary>그 외 새 공고 {len(low)}건 (적합도 낮음, 눌러서 펼치기)</summary>", ""]
        lines += [f"- {SITE_NAMES.get(n.source)} · 점수 {n.fit} · [{_md_title(n)}]({n.url})"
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


def _item(n: Notice, now: datetime, group=None) -> dict:
    d = {
        "site": SITE_NAMES.get(n.source), "source": n.source, "title": n.title, "url": n.url,
        "org": n.org, "budget": format_krw(n.budget), "deadline": _deadline(n),
        "deadline_iso": n.deadline.isoformat() if n.deadline else None,
        "posted": n.posted.isoformat() if n.posted else None, "posted_has_time": n.posted_has_time,
        "field": n.field_name,
        "fit": n.fit, "fit_reasons": [r.split("(")[0] for r in n.fit_reasons], "flags": n.flags,
        "special": _special(n, now), "bid_limits": n.extra.get("bid_limits", []),
    }
    if group:
        title, sites, *opts = group
        d["group"] = title
        d["template"] = template_block(title, sites, *opts, [n], now, own_only=True)
    if n.extra.get("watch_reason"):
        d["watch_reason"] = n.extra["watch_reason"]
    return d


def to_site_data(kept: list[Notice], status: dict[str, str], now: datetime, notes=None,
                 span=None, watch: list[Notice] | None = None) -> dict:
    """웹페이지(GitHub Pages)가 읽는 하루치 보고서 데이터."""
    high, low = _split(kept)
    groups = []
    for g in GROUPS:
        items = sorted((n for n in high if n.source in g[1]), key=_sort_key)
        groups.append({"title": g[0], "items": [_item(n, now, g) for n in items],
                       "template": template_block(*g, items, now)})
    counts = []
    for key, name in config.SITES:
        high_n = sum(1 for n in high if n.source == key)
        counts.append({"site": name, "count": high_n, "status": (status or {}).get(key, ""),
                       "note": (notes or {}).get(key, "")})
    return {
        "date": f"{now:%Y-%m-%d}", "updated": f"{now:%Y-%m-%d %H:%M}",
        "window": [_when(span[0]), _when(span[1])] if span else None,
        "counts": counts, "groups": groups,
        "watch": [_item(n, now) for n in sorted(watch or [], key=_sort_key)],
        "low": [_item(n, now) for n in low],
    }
