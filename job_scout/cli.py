"""명령줄 실행: python -m job_scout [옵션]"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

import json

from . import config, filters, report, window
from .sources import COLLECTORS
from .sources import g2b as g2b_source


def _report(notices, rep_now, now, span, status, notes, failed, out, show_excluded, latest, day=None):
    """한 보고서(하루치)를 만들어 저장합니다. latest=True 면 README·latest.json(가장 최근 보고서)도 바꿉니다."""
    day = day or rep_now.date()
    kept, dropped = filters.select(notices, now)
    watch = filters.watch_list(dropped, now)
    # 보여줄 나라장터 공고만 상세 화면에서 투찰제한(지역·업종·실적)을 읽어 특이사항에 넣습니다.
    shown = [n for n in kept if n.fit >= config.FIT_THRESHOLD] + watch
    got = g2b_source.add_bid_limits(shown)
    if got:
        print(f"[g2b] 투찰제한 확인 {got}건", file=sys.stderr)
    kept, watch = filters.apply_bid_regions(kept, watch)
    stamp = datetime.combine(day, rep_now.time())
    text = report.build(kept, status, stamp, notes, span, watch)
    if show_excluded and dropped:
        text += "\n--- 제외된 공고 ---\n" + "\n".join(f"- [{r}] {n.title}" for n, r in dropped) + "\n"
    print(text)
    if not out:
        return
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"공고리서치_{day:%y%m%d}.txt"
    path.write_text(text, encoding="utf-8")
    if latest:
        # GitHub에서 reports 폴더를 열면 바로 보이는 최신 보고서
        (out / "README.md").write_text(report.build_markdown(kept, status, stamp, notes, span, watch), encoding="utf-8")
        (out / "latest.json").write_text(json.dumps(
            {"date": f"{day:%Y-%m-%d}", "window": [d.isoformat() for d in span] if span else None,
             "notices": report.to_json(kept, stamp, span)}, ensure_ascii=False, indent=1), encoding="utf-8")
    # 웹페이지(GitHub Pages)용 날짜별 데이터
    (out / "data").mkdir(exist_ok=True)
    day_file = out / "data" / f"{day:%Y-%m-%d}.json"
    previous = json.loads(day_file.read_text(encoding="utf-8")) if day_file.exists() else None
    site = keep_previous(report.to_site_data(kept, status, stamp, notes, span, watch), previous, failed)
    site["updated"] = f"{now:%Y-%m-%d %H:%M}"
    site["final"] = span is not None and now >= window.cutoff(day)
    day_file.write_text(json.dumps(site, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {path}", file=sys.stderr)


RETRIES = 2
RETRY_WAIT = 60  # 초


def keep_previous(site: dict, previous: dict | None, failed: set[str]) -> dict:
    """수집에 실패한 사이트는 같은 날 앞서 성공한 결과를 그대로 보여줍니다(페이지가 비지 않게)."""
    if not previous or not failed:
        return site
    import copy
    site = copy.deepcopy(site)
    names = {name: key for key, name in config.SITES}
    old_counts = {c["site"]: c for c in previous.get("counts", [])}
    for c in site["counts"]:
        key = names.get(c["site"])
        old = old_counts.get(c["site"])
        if key in failed and old and not old.get("status"):
            c["count"] = old["count"]
            c["note"] = f"이번 수집 실패 - {previous.get('updated', '')[-5:]} 수집 결과 표시"
            c["kept"] = True
    kept_keys = {names[c["site"]] for c in site["counts"] if c.get("kept")}
    if not kept_keys:
        return site
    old_groups = {g["title"]: g for g in previous.get("groups", [])}
    for g in site["groups"]:
        g["items"] += [i for i in old_groups.get(g["title"], {}).get("items", []) if i.get("source") in kept_keys]
    site["watch"] += [i for i in previous.get("watch", []) if i.get("source") in kept_keys]
    site["low"] += [i for i in previous.get("low", []) if i.get("source") in kept_keys]
    return site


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
        # 사이트가 잠깐 안 될 때가 있어서, 실패하면 1분·2분 뒤 다시 시도합니다.
        for attempt in range(RETRIES + 1):
            try:
                items = COLLECTORS[key].collect(days=args.days, now=now)
                note = getattr(COLLECTORS[key], "LAST_NOTE", "")
                if note:
                    notes[key] = note
                print(f"[{key}] {len(items)}건 수집" + (f" ({note})" if note else ""), file=sys.stderr)
                collected.extend(items)
                status.pop(key, None)
                break
            except Exception as e:  # 한 사이트가 실패해도 나머지는 계속합니다
                status[key] = str(e)
                print(f"[{key}] 수집 실패({attempt + 1}번째): {e}", file=sys.stderr)
                if attempt < RETRIES:
                    time.sleep(RETRY_WAIT * (attempt + 1))
    failed = {k for k in status if k in COLLECTORS and k in wanted}

    out = Path(args.out) if args.out != "-" else None
    if args.all:
        _report(collected, now, now, None, status, notes, failed, out, args.show_excluded, latest=True)
        return 0

    seen = window.load_seen(out) if out else {}
    finalized = window.load_finalized(out) if out else None
    closing = window.days_to_close(now, finalized) if out else []
    preview = window.preview_day(now)
    if not out:  # 저장 없이 볼 때는 지금 기준 하나만
        closing, preview = [], preview or window.last_closed_day(now)
    # 1) 17시 마감이 지난 날: 그날 기준(전 영업일 17시 ~ 그날 17시)으로 정리하고 '보고 완료'로 기록
    for day in closing:
        span = window.report_window(day)
        before = window.seen_before(seen, day)
        fresh = [n for n in collected if window.is_new(n, *span, before)]
        print(f"[{day}] 마감 정리: 새 공고 {len(fresh)}건 ({span[0]:%m-%d %H:%M} ~ {span[1]:%m-%d %H:%M})", file=sys.stderr)
        rep_now = now if now.date() == day else span[1]
        _report(fresh, rep_now, now, span, status, notes, failed, out, args.show_excluded,
                latest=(preview is None and day == closing[-1]))
        tag = f"{day:%Y-%m-%d}"
        for n in collected:  # 그날 이후 등록된 공고는 다음 보고서 몫이라 기록하지 않습니다
            if n.key not in seen and (n.posted is None or n.posted.date() <= day):
                seen[n.key] = tag
        window.save_seen(out, seen)
        window.save_finalized(out, day)
    # 2) 아직 17시 전인 다음 보고서: 전 영업일 17시 ~ 지금 (미리보기, 기록하지 않음)
    if preview is not None:
        end = window.cutoff(preview)
        span = (window.previous_business_day(end).replace(hour=config.CUTOFF_HOUR), min(now, end))
        if not out and window.last_closed_day(now) == preview:
            span = window.report_window(preview)
        before = window.seen_before(seen, preview)
        fresh = [n for n in collected if window.is_new(n, *span, before)]
        print(f"[{preview}] 새 공고: {len(fresh)}건 / 전체 {len(collected)}건 "
              f"({span[0]:%m-%d %H:%M} ~ {span[1]:%m-%d %H:%M})", file=sys.stderr)
        _report(fresh, now, now, span, status, notes, failed, out, args.show_excluded, latest=True, day=preview)
    return 0
