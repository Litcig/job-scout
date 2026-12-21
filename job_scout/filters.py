"""선별(제외 판정)과 분야 분류.

원칙: 확실히 해당할 때만 제외하고, 애매하면 포함합니다.
"""
from __future__ import annotations

import re
from datetime import datetime

from . import config
from .models import Notice
from .util import format_krw


def has_keyword(text: str, keywords) -> bool:
    """영문 키워드(AI, AX 등)는 다른 영문 단어 일부와 겹치지 않을 때만 맞는 것으로 봅니다."""
    for kw in keywords:
        if kw.isascii():
            if re.search(rf"(?<![A-Za-z]){re.escape(kw)}(?![A-Za-z])", text):
                return True
        elif kw in text:
            return True
    return False


def has_g2b_ai(title: str) -> bool:
    """'AI', 'AX' 단어 또는 'HyperAI', 'OpenAI' 처럼 소문자 뒤에 붙은 AI 도 인정합니다."""
    return has_keyword(title, config.G2B_KEYWORDS) or bool(re.search(r"(?<=[a-z])AI(?![A-Za-z])", title))


def _g2b_text(title: str) -> str:
    """'AI연구원', '연구소' 같은 기관 이름 속 '연구'가 R&D로 잘못 잡히지 않게 지웁니다."""
    return re.sub(r"연구(원|소|센터|단지|재단|회)", " ", title)


def detect_regions(n: Notice) -> set[str]:
    """지역 필드나 공고명의 [서울]·(부산) 같은 표기에서 시·도를 찾습니다."""
    texts = [n.region] if n.region else []
    texts += re.findall(r"[\[(【<]([^\])】>]{1,20})[\])】>]", n.title)
    found = set()
    for t in texts:
        for region, aliases in config.REGION_ALIASES.items():
            if any(a in t for a in aliases):
                found.add(region)
    if n.source == "g2b" and n.org:
        # 나라장터는 수요기관 위치에서 용역을 수행하는 경우가 많아, 수요기관 이름의 시·도·시군도 봅니다.
        # (공고기관인 'OO지방조달청'은 계약만 맡는 곳이라 보지 않습니다.)
        found |= org_regions(n.org.split(" / ")[0])
    if n.source in ("bizinfo", "kstartup"):
        # 지원사업은 '대구 AI 창업', '경북AI센터'처럼 괄호 없이 지역을 쓰기도 합니다.
        # 지역 이름 뒤가 띄어쓰기·영문·숫자·'시/도/구/군' 등일 때만 지역으로 봅니다. ('부산대학교'는 제외)
        for region, aliases in config.REGION_ALIASES.items():
            for a in aliases:
                if re.search(rf"(?<![가-힣]){a}(?=$|[^가-힣]|시|도|광역|특별|구|군)", n.title):
                    found.add(region)
    return found


def org_regions(org: str) -> set[str]:
    """기관 이름 속 시·도·시군 이름. '발전주식회사'의 '전주', '순천향대'의 '순천'처럼 다른 낱말 속 글자는 무시합니다."""
    if not org or "조달청" in org:
        return set()
    found = set()
    for region, aliases in config.REGION_ALIASES.items():
        if region == "전국":
            continue
        for a in aliases:
            tail = "(?=특별|시)" if a == "세종" else ""  # '세종대학교'(서울)는 세종시가 아님
            if re.search(rf"(?<![가-힣]){a}{tail}", org):
                found.add(region)
    for region, cities in config.CITY_REGIONS.items():
        for c in cities:
            if re.search(rf"(?<![가-힣]){c}(?=시|군|대|과학|보건|교육|의료|산업|$|[^가-힣])", org):
                found.add(region)
    return found


def exclusion_reason(n: Notice, now: datetime, skip=()) -> str | None:
    """제외해야 하면 그 이유를, 포함하면 None을 돌려줍니다. skip 에 든 검사(overseas, region, budget)는 건너뜁니다."""
    if n.deadline and n.deadline < now:
        return "마감"
    if re.fullmatch(r"(?i)\s*(test|테스트|시험)\s*\d*\s*", n.title):
        return "시험용 공고"
    if "overseas" not in skip and has_keyword(n.title, config.OVERSEAS_KEYWORDS):
        return OVERSEAS_REASON
    regions = detect_regions(n)
    if "region" not in skip and regions and not regions & config.ALLOWED_REGIONS:
        return f"수행 불가 지역({', '.join(sorted(regions))})"
    if "budget" not in skip and n.budget is not None and n.budget <= config.MIN_BUDGET:
        return BUDGET_REASON
    if "deeptech" not in skip and is_deeptech(n):
        return DEEPTECH_REASON
    if "devbudget" not in skip and is_big_dev(n):
        return DEV_BUDGET_REASON
    if has_keyword(n.title, config.UNRELATED_KEYWORDS) and not has_keyword(n.title, config.AI_AX_KEYWORDS):
        return "무관 분야"
    if n.source == "g2b" and has_keyword(n.title, config.G2B_EXCLUDE_KEYWORDS):
        return "구매·시설 용역"
    if not is_relevant(n):
        return "교육·R&D·AI솔루션 아님" if n.source == "g2b" and has_keyword(n.title, config.G2B_KEYWORDS) else "키워드 무관"
    return None


def is_relevant(n: Notice) -> bool:
    """사이트별 수집 범위에 맞는지 봅니다."""
    if n.source == "g2b":
        # 검색은 부분일치라서, 공고명에 AI/AX가 단어로 들어 있는지 다시 확인하고
        # 교육·R&D 관련 또는 AI 플랫폼·솔루션 구축·고도화 용역만 남깁니다.
        text = _g2b_text(n.title)
        return has_g2b_ai(n.title) and (
            has_keyword(text, config.G2B_FOCUS_KEYWORDS) or has_keyword(text, config.G2B_RND_KEYWORDS)
            or has_keyword(n.title, config.G2B_SOLUTION_KEYWORDS))
    if n.source == "g2b" and n.org:
        # 나라장터는 수요기관 위치에서 용역을 수행하는 경우가 많아, 수요기관 이름의 시·도·시군도 봅니다.
        # (공고기관인 'OO지방조달청'은 계약만 맡는 곳이라 보지 않습니다.)
        found |= org_regions(n.org.split(" / ")[0])
    if n.source in ("bizinfo", "kstartup"):
        text = " ".join([n.title, n.summary, n.extra.get("category", ""), n.extra.get("hashtags", "")])
        keywords = config.MAIN_KEYWORDS + config.AI_AX_KEYWORDS + config.RND_KEYWORDS
        return has_keyword(text, keywords)
    return True  # NIPA·SMTECH·IRIS 는 키워드 없이 전체


def _field_text(n: Notice) -> str:
    text = n.title
    for w in config.EDU_NOT_WORDS:  # 기관 이름 속 '교육'은 빼고 봅니다
        text = text.replace(w, " ")
    return text


def classify(n: Notice) -> str:
    """템플릿 분야: 교육 / 컨설팅 / 기타 (공고명 기준, 둘 다 맞으면 교육)."""
    text = _field_text(n)
    for name, keywords in config.FIELD_RULES:
        if has_keyword(text, keywords):
            return name
    return config.DEFAULT_FIELD


def _first(text: str, keywords) -> str | None:
    return next((k for k in keywords if has_keyword(text, [k])), None)


def is_deeptech(n: Notice) -> bool:
    """반도체·바이오 같은 딥테크 공고. 교육 분야 공고는 남깁니다."""
    return bool(_first(n.title, config.DEEPTECH_KEYWORDS)) and classify(n) != "교육 분야"


def is_big_dev(n: Notice) -> bool:
    """나라장터 개발 용역(개발·구축·시스템 등)인데 사업비가 5억 원을 넘는 공고."""
    return (n.source == "g2b" and n.budget is not None and n.budget > config.DEV_MAX_BUDGET
            and has_keyword(n.title, config.DEV_KEYWORDS))


def fit_score(n: Notice) -> tuple[int, list[str]]:
    """우리 팀 적합도 점수와 그 근거. 공고명·지원분야로만 판단하는 1차 점수입니다."""
    text = " ".join([n.title, n.extra.get("category", ""), n.extra.get("hashtags", "")])
    if n.source == "g2b":
        text = _g2b_text(text)
    score, reasons = 0, []
    rules = config.FIT_RULES + (config.G2B_FIT_RULES if n.source == "g2b" else config.FIT_PENALTIES)
    for points, reason, keywords in rules:
        if has_keyword(text, keywords):
            score += points
            reasons.append(f"{reason}({points:+d})")
    if n.source == "g2b" and "AI·AX(+3)" not in reasons and has_g2b_ai(text):
        score += 3
        reasons.insert(0, "AI·AX(+3)")
    if n.source == "g2b" and has_keyword(text, config.G2B_PLATFORM_WORDS) and has_keyword(text, config.G2B_DEV_WORDS):
        score += 2
        reasons.append("플랫폼 개발(+2)")
    points, reason, keywords = config.CORE_FIT_RULE
    if has_keyword(text, keywords):
        score += points
        reasons.append(f"{reason}({points:+d})")
    domain = config.LOW_FIT_DOMAINS + (config.G2B_DOMAIN_PENALTY if n.source == "g2b" else [])
    if has_keyword(text, domain):
        score -= 3
        reasons.append("관련성 낮은 분야(피지컬AI·항만·반도체 등)(-3)")
    field = n.field_name or classify(n)
    if n.source in config.SUPPORT_SOURCES and field in config.SUPPORT_SKIP_FIELDS:
        score += config.SUPPORT_SKIP_PENALTY
        reasons.append(f"지원사업 {field.split()[0]}(지원받는 공고라 제외)({config.SUPPORT_SKIP_PENALTY:+d})")
    if n.source in config.RND_SOURCES and not any(r.startswith("사업화·R&D") for r in reasons):
        score += 1
        reasons.append("R&D(+1)")
    if n.budget and n.budget >= 100_000_000:
        score += 1
        reasons.append("사업비 1억 이상(+1)")
    return score, reasons


def _norm_title(t: str) -> str:
    return re.sub(r"[\s\[\]()「」『』<>\"'·,.\-]", "", t)


def select(notices: list[Notice], now: datetime | None = None):
    """(포함 목록, [(제외 공고, 이유)]) 를 돌려줍니다. 사이트 간 중복 공고는 하나만 남깁니다."""
    now = now or datetime.now()
    kept, dropped, seen = [], [], set()
    for n in notices:
        reason = exclusion_reason(n, now)
        if reason:
            dropped.append((n, reason))
            continue
        key = _norm_title(n.title)
        if key in seen:
            dropped.append((n, "중복"))
            continue
        seen.add(key)
        n.field_name = classify(n)
        n.fit, n.fit_reasons = fit_score(n)
        n.flags = []
        if n.deadline and (n.deadline - now).days < config.SHORT_DEADLINE_DAYS:
            n.flags.append("기한 짧음")
        if n.source == "g2b" and has_keyword(n.title, config.G2B_FOCUS_KEYWORDS):
            n.flags.append("교육")
        elif n.source == "g2b" and has_keyword(_g2b_text(n.title), config.G2B_RND_KEYWORDS):
            n.flags.append("R&D")
        kept.append(n)
    return kept, dropped


BUDGET_REASON = "사업비 5천만 원 이하"
OVERSEAS_REASON = "해외 사업"
DEEPTECH_REASON = "딥테크 분야"
DEV_BUDGET_REASON = "개발 용역 사업비 5억 원 초과"


def _watch_reason(n: Notice, reason: str) -> str | None:
    """'참고' 칸에 보여줄 '적합하지 않은 사유' 한 줄. 참고 대상이 아닌 제외 이유면 None."""
    if reason == BUDGET_REASON:
        return f"사업비 5천만 원 이하({format_krw(n.budget)})"
    if reason == OVERSEAS_REASON:
        kw = next((k for k in config.OVERSEAS_KEYWORDS if has_keyword(n.title, [k])), "해외")
        return f"해외 사업 - 해외에서 수행·진출하는 사업으로 보임('{kw}')"
    if reason == DEEPTECH_REASON:
        return f"딥테크 분야 - 바이오·반도체 같은 전문 기술 분야로 보임('{_first(n.title, config.DEEPTECH_KEYWORDS)}')"
    if reason == DEV_BUDGET_REASON:
        return f"개발 용역 사업비 5억 원 초과({format_krw(n.budget)})"
    if reason.startswith("수행 불가 지역"):
        return reason.replace("수행 불가 지역(", "수행 불가 지역 - ").rstrip(")") + f" 소재·수행 사업 ({config.ALLOWED_REGION_TEXT}만 가능)"
    return None


def watch_list(dropped, now: datetime | None = None) -> list[Notice]:
    """적합도는 높지만 해외·지역·예산 같은 '적합하지 않은 사유'로 빠진 공고. 보고서 '참고' 칸에 사유와 함께 보여줍니다.

    그 사유가 없었어도 다른 이유(마감, 무관 분야, 구매·시설 등)로 빠졌을 공고는 넣지 않습니다.
    각 공고의 사유는 n.extra["watch_reason"] 에 넣습니다.
    """
    now = now or datetime.now()
    out, seen = [], set()
    for n, reason in dropped:
        why = _watch_reason(n, reason)
        if not why or _norm_title(n.title) in seen:
            continue
        if exclusion_reason(n, now, skip=("overseas", "region", "budget", "deeptech", "devbudget")):
            continue
        n.field_name = classify(n)
        n.fit, n.fit_reasons = fit_score(n)
        if n.fit >= config.FIT_THRESHOLD:
            seen.add(_norm_title(n.title))
            n.extra["watch_reason"] = why
            out.append(n)
    return out


def _region_of(name: str) -> set[str]:
    return org_regions(name)


def apply_bid_regions(kept: list[Notice], watch: list[Notice]):
    """나라장터 투찰 지역제한(본사 소재지)이 우리 가능 지역을 하나도 포함하지 않으면 참고 목록으로 옮깁니다."""
    stay = []
    for n in kept:
        names = n.extra.get("bid_regions") or []
        regions = set().union(*(_region_of(x) for x in names)) if names else set()
        if names and regions and not regions & config.ALLOWED_REGIONS:
            n.extra["watch_reason"] = f"투찰 지역제한 - {', '.join(names)} 업체만 입찰 가능 (본사 소재지 기준)"
            watch = watch + [n]
        else:
            stay.append(n)
    return stay, watch
