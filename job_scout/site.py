"""웹페이지(GitHub Pages) 만들기: python -m job_scout.site reports site

reports/data/날짜.json 을 모아 site/index.html 한 장으로 만듭니다. 최근 60일치를 날짜로 골라 볼 수 있습니다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

KEEP_DAYS = 60
TEMPLATE = Path(__file__).with_name("site_template.html")
GUIDE = Path(__file__).with_name("site_guide.html")


def build(reports: Path, out: Path) -> Path:
    files = sorted((reports / "data").glob("*.json"))[-KEEP_DAYS:]
    days = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    days.reverse()  # 최신 날짜가 먼저
    data = json.dumps(days, ensure_ascii=False).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/[]", data)
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(html, encoding="utf-8")
    (out / "guide.html").write_text(GUIDE.read_text(encoding="utf-8"), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return out / "index.html"


if __name__ == "__main__":
    reports = Path(sys.argv[1] if len(sys.argv) > 1 else "reports")
    out = Path(sys.argv[2] if len(sys.argv) > 2 else "site")
    print(f"저장: {build(reports, out)}")
