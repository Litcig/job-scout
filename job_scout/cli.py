"""명령줄 실행: python -m job_scout [옵션]"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from . import config, filters, report
from .sources import COLLECTORS


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="job_scout", description="정부지원사업·용역 공고 수집기")
    p.add_argument("--sites", default=",".join(COLLECTORS),
                   help=f"수집할 사이트(쉼표 구분). 가능: {', '.join(COLLECTORS)}")
    p.add_argument("--days", type=int, default=30, help="나라장터: 최근 며칠 동안 게시된 공고를 볼지 (기본 30)")
    p.add_argument("--out", default="reports", help="보고서를 저장할 폴더 (기본 reports). '-' 면 저장하지 않음")
    p.add_argument("--show-excluded", action="store_true", help="제외된 공고와 이유도 출력")
    args = p.parse_args(argv)

    now = datetime.now()
    wanted = [s.strip() for s in args.sites.split(",") if s.strip()]
    status = {key: "수집기 준비 중" for key, _ in config.SITES if key not in COLLECTORS}
    collected = []
    notes: dict[str, str] = {}
    for key in wanted:
        if key not in COLLECTORS:
            print(f"알 수 없는 사이트: {key}", file=sys.stderr)
            return 2
    for key, _ in config.SITES:
        if key not in COLLECTORS:
            continue
        if key not in wanted:
            status[key] = "이번 실행에서 제외"
            continue
        try:
            items = COLLECTORS[key].collect(days=args.days, now=now)
            note = getattr(COLLECTORS[key], "LAST_NOTE", "")
            if note:
                notes[key] = note
            print(f"[{key}] {len(items)}건 수집" + (f" ({note})" if note else ""), file=sys.stderr)
            collected.extend(items)
        except Exception as e:  # 한 사이트가 실패해도 나머지는 계속합니다
            status[key] = str(e)
            print(f"[{key}] 수집 실패: {e}", file=sys.stderr)

    kept, dropped = filters.select(collected, now)
    text = report.build(kept, status, now, notes)
    if args.show_excluded and dropped:
        text += "\n--- 제외된 공고 ---\n" + "\n".join(f"- [{r}] {n.title}" for n, r in dropped) + "\n"
    print(text)
    if args.out != "-":
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"공고리서치_{now:%y%m%d}.txt"
        path.write_text(text, encoding="utf-8")
        # GitHub에서 reports 폴더를 열면 바로 보이는 최신 보고서
        (out / "README.md").write_text(report.build_markdown(kept, status, now, notes), encoding="utf-8")
        print(f"저장: {path}, {out / 'README.md'}", file=sys.stderr)
    return 0
