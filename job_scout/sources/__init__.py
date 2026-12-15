"""사이트별 수집기. 각 모듈은 SOURCE 와 collect(**opts) -> list[Notice] 를 제공합니다.

- 공식 API: g2b(나라장터), bizinfo(기업마당), kstartup(K-스타트업)
- 공식 API 없음(게시판 읽기): nipa, smtech, iris
"""
from . import bizinfo, g2b, iris, kstartup, nipa, smtech

COLLECTORS = {m.SOURCE: m for m in (g2b, bizinfo, kstartup, nipa, smtech, iris)}
