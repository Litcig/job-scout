from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Notice:
    """사이트와 상관없이 같은 모양으로 맞춘 공고 한 건."""

    source: str                      # 수집 사이트 key (config.SITES)
    title: str                       # 공고명
    url: str                         # 공고 링크
    org: str = ""                    # 발주부서·주관기관
    budget: int | None = None        # 예산(원). 모르면 None
    budget_text: str = ""            # 예산을 숫자로 못 바꿀 때 보여줄 글
    deadline: datetime | None = None  # 마감일시. 상시·미정이면 None
    deadline_text: str = ""          # 마감일을 날짜로 못 바꿀 때 보여줄 글
    summary: str = ""                # 핵심과업
    target: str = ""                 # 신청대상
    region: str = ""                 # 지역 정보(사이트가 주는 경우)
    extra: dict = field(default_factory=dict)

    # 선별 단계에서 채워지는 값
    field_name: str = ""             # 분야
    flags: list[str] = field(default_factory=list)  # '기한 짧음', '교육' 등
