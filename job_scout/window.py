"""'새로 올라온 공고만' 고르기.

기준: 전 영업일 17시 ~ 오늘 17시에 등록된 공고.
월요일이면 금요일 17시부터(금·토·일 포함)입니다. 공휴일은 따로 계산하지 않습니다.

사이트마다 등록 '시각'까지 주는 곳(나라장터)과 '날짜'만 주는 곳이 있습니다.
- 시각이 있으면: 기준 시간 안인지 그대로 봅니다.
- 날짜만 있으면: 전 영업일~오늘 날짜면 후보로 보고, 이미 보고한 공고(seen.json)는 뺍니다.
  그래서 빠지는 공고 없이, 같은 공고가 두 번 나오지도 않습니다.
- 등록일을 모르면: 이미 보고한 적 없는 공고만 새 공고로 봅니다.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from . import config
from .models import Notice


def previous_business_day(d: datetime) -> datetime:
    d -= timedelta(days=1)
    while d.weekday() >= 5:  # 토·일
        d -= timedelta(days=1)
    return d


def window(now: datetime) -> tuple[datetime, datetime]:
    """(시작, 끝).

    평일: 끝은 오늘 17시(아직 17시 전이면 지금), 시작은 전 영업일 17시.
    주말: 끝은 지금, 시작은 금요일 17시.
    """
    at_cut = dict(hour=config.CUTOFF_HOUR, minute=0, second=0, microsecond=0)
    if now.weekday() >= 5:
        return previous_business_day(now).replace(**at_cut), now
    end = min(now, now.replace(**at_cut))
    return previous_business_day(now).replace(**at_cut), end


def is_official_run(now: datetime) -> bool:
    return now.weekday() < 5 and now.hour >= config.CUTOFF_HOUR


def cutoff(d) -> datetime:
    return datetime(d.year, d.month, d.day, config.CUTOFF_HOUR)


def next_business_day(d: datetime) -> datetime:
    d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def last_closed_day(now: datetime):
    """17시 마감이 이미 지난 가장 최근 평일(날짜). 평일 17시 이후면 오늘, 아니면 전 영업일."""
    if now.weekday() < 5 and now >= cutoff(now):
        return now.date()
    return previous_business_day(now).date()


def report_window(day) -> tuple[datetime, datetime]:
    """day 의 '새 공고' 기준: 전 영업일 17시 ~ day 17시. 실행이 늦어져도 이 기준은 바뀌지 않습니다."""
    end = cutoff(day)
    return previous_business_day(end).replace(hour=config.CUTOFF_HOUR), end


def days_to_close(now: datetime, finalized) -> list:
    """아직 17시 마감 정리를 못 한 날들(오래된 것부터, 최대 5일).

    GitHub 예약 실행이 늦거나 빠져도 다음 실행이 그날 기준(전 영업일 17시 ~ 그날 17시)으로 채웁니다.
    같은 날 17시 이후에 다시 돌면 그날 정리를 새로 고칩니다.
    """
    last = last_closed_day(now)
    if finalized is None:
        return [last]
    if finalized > last:
        return []
    if finalized == last:
        return [last] if now.date() == last else []
    days, d = [], last
    while d > finalized and len(days) < 5:
        days.append(d)
        d = previous_business_day(cutoff(d)).date()
    return sorted(days)


def preview_day(now: datetime):
    """아직 17시 마감 전인 다음 보고서 날짜(평일 17시 전이면 오늘, 주말이면 다음 월요일). 평일 17시 이후면 None."""
    if now.weekday() < 5:
        return None if now >= cutoff(now) else now.date()
    return next_business_day(now).date()


def is_new(n: Notice, start: datetime, end: datetime, seen: set[str]) -> bool:
    if n.posted is None:
        return n.key not in seen
    if n.posted_has_time:
        return start < n.posted <= end
    return start.date() <= n.posted.date() <= end.date() and n.key not in seen


def load_seen(folder: Path) -> dict[str, str]:
    """{공고 키: 처음 보고한 날짜(YYYY-MM-DD)}. 예전 목록 형식도 읽습니다."""
    path = folder / config.SEEN_FILE
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    if isinstance(data, list):
        return {k: "0000-00-00" for k in data}
    return dict(data.get("seen", data)) if isinstance(data, dict) else {}


def seen_before(seen: dict[str, str], day) -> set[str]:
    """day 보다 앞선 날 보고한 공고. (같은 날 다시 정리해도 결과가 같게)"""
    d = f"{day:%Y-%m-%d}"
    return {k for k, v in seen.items() if v < d}


def load_finalized(folder: Path):
    path = folder / config.STATE_FILE
    try:
        v = json.loads(path.read_text(encoding="utf-8")).get("finalized")
        return datetime.strptime(v, "%Y-%m-%d").date() if v else None
    except (ValueError, OSError, AttributeError):
        return None


def save_finalized(folder: Path, day) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / config.STATE_FILE).write_text(json.dumps({"finalized": f"{day:%Y-%m-%d}"}), encoding="utf-8")


def save_seen(folder: Path, seen: dict[str, str], keep: int = 20000) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    items = dict(sorted(seen.items(), key=lambda kv: kv[1])[-keep:])
    (folder / config.SEEN_FILE).write_text(json.dumps(items, ensure_ascii=False, indent=0), encoding="utf-8")
