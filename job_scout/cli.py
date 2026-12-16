"""명령줄 실행: python -m job_scout [옵션]"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import json

from . import config, filters, report, window
from .sources import COLLECTORS
from .sources import g2b as g2b_source


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="job_scout", description="정부지원사업·용역 공고 수집기")
    p.add_argument("--sites", default=",".join(COLLECTORS),
                   help=f"수집할 사이트(쉼표 구분). 가능: {', '.join(COLLECTORS)}")
    p.add_argument("--days", type=int, default=30, help="나라장터: 최근 며칠 동안 게시된 공고를 볼지 (기본 30)")
    p.add_argument("--out", default="reports", help="보고서를 저장할 폴더 (기본 reports). '-' 면 저장하지 않음")
    p.add_argument("--all", action="store_true", help="새 공고만이 아니라 진행 중인 공고 전체를 봄")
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

    out = Path(args.out) if args.out != "-" else None
    span = None
    if not args.all:
        span = window.window(now)
        seen = window.load_seen(out) if out else set()
        fresh = [n for n in collected if window.is_new(n, *span, seen)]
        print(f"새 공고: {len(fresh)}건 / 전체 {len(collected)}건 "
              f"({span[0]:%m-%d %H:%M} ~ {span[1]:%m-%d %H:%M})", file=sys.stderr)
        # 평일 17시 이후 실행만 '보고 완료'로 기록합니다. 그 전에 돌린 수동 실행은 미리보기라서,
        # 17시 정규 실행에서 같은 공고가 빠지지 않게 기록하지 않습니다.
        if out and window.is_official_run(now):
            window.save_seen(out, seen | {n.key for n in collected})
        collected = fresh
    kept, dropped = filters.select(collected, now)
    watch = filters.watch_list(dropped, now)
    # 보여줄 나라장터 공고만 상세 화면에서 투찰제한(지역·업종·실적)을 읽어 특이사항에 넣습니다.
    shown = [n for n in kept if n.fit >= config.FIT_THRESHOLD] + watch
    got = g2b_source.add_bid_limits(shown)
    if got:
        print(f"[g2b] 투찰제한 확인 {got}건", file=sys.stderr)
    text = report.build(kept, status, now, notes, span, watch)
    if args.show_excluded and dropped:
        text += "\n--- 제외된 공고 ---\n" + "\n".join(f"- [{r}] {n.title}" for n, r in dropped) + "\n"
    print(text)
    if out:
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"공고리서치_{now:%y%m%d}.txt"
        path.write_text(text, encoding="utf-8")
        # GitHub에서 reports 폴더를 열면 바로 보이는 최신 보고서
        (out / "README.md").write_text(report.build_markdown(kept, status, now, notes, span, watch), encoding="utf-8")
        # 자동 정리(클로드)가 읽는 '적합도 높은 새 공고' 목록
        (out / "latest.json").write_text(json.dumps(
            {"date": f"{now:%Y-%m-%d}", "window": [d.isoformat() for d in span] if span else None,
             "notices": report.to_json(kept, now, span)}, ensure_ascii=False, indent=1), encoding="utf-8")
        # 웹페이지(GitHub Pages)용 날짜별 데이터
        (out / "data").mkdir(exist_ok=True)
        (out / "data" / f"{now:%Y-%m-%d}.json").write_text(json.dumps(
            report.to_site_data(kept, status, now, notes, span, watch), ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"저장: {path}, {out / 'README.md'}", file=sys.stderr)
    return 0
