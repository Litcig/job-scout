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


def is_new(n: Notice, start: datetime, end: datetime, seen: set[str]) -> bool:
    if n.posted is None:
        return n.key not in seen
    if n.posted_has_time:
        return start < n.posted <= end
    return start.date() <= n.posted.date() <= end.date() and n.key not in seen


def load_seen(folder: Path) -> set[str]:
    path = folder / config.SEEN_FILE
    if not path.exists():
        return set()
    try:
        return set(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, OSError):
        return set()


def save_seen(folder: Path, seen: set[str], keep: int = 20000) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    items = sorted(seen)[-keep:]
    (folder / config.SEEN_FILE).write_text(json.dumps(items, ensure_ascii=False, indent=0), encoding="utf-8")
