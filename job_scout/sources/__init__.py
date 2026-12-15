"""사이트별 수집기. 각 모듈은 SOURCE 와 collect(**opts) -> list[Notice] 를 제공합니다.

NIPA·SMTECH·IRIS 는 공식 API가 없어 아직 수집기가 없습니다(README 참고).
"""
from . import bizinfo, g2b, kstartup

COLLECTORS = {m.SOURCE: m for m in (g2b, bizinfo, kstartup)}
