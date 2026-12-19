"""일일 실거래 스냅샷: 매매·전월세 (docs/ARCHITECTURE.md 4.1).

매일 06:00 KST 에 수도권 시군구 × [당월, 전월] 을 받아 deals·rents / *_events / snapshot_runs 에 반영한다.
매매는 여기에 2~11개월 전 달 중 하나를 날마다 돌아가며 더 받는다(recheck_month): 계약 몇 달 뒤 신고되는 해제가
전고점·신고가에 남지 않도록, 지난 1년 안 모든 달을 10일에 한 번씩 다시 확인한다(시군구당 하루 1회 추가 호출).

    python -m jobs.daily                       # 수도권 전체, 매매+전월세, 당월·전월, DB 경로는 HC_DB_BACKEND (기본 api)
    python -m jobs.daily --regions seoul --kinds trade --db psql
    python -m jobs.daily --regions seoul --months 202001-202508 --bootstrap --skip-done   # 과거 이력 (이어받기)

한 칸이 실패해도 나머지는 계속하고, 실패가 있으면 종료 코드 1 로 끝난다(Actions 에서 빨갛게 보이도록).
호출 한도 초과(QuotaExceeded)면 즉시 멈추고 종료 코드 2. --skip-done 으로 다음 날 이어서 받는다.
비밀 값은 출력하지 않는다.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from zoneinfo import ZoneInfo

from collector.db import DbError, connect
from collector.pg_store import KINDS, BootState, apply_snapshot_pg, complexes_sql, done_cells
from collector.regions import REGIONS, select_regions
from collector.sources.molit import ApiError, QuotaExceeded, fetch_rents, fetch_trades, stop_why

FETCH = {"trade": fetch_trades, "rent": fetch_rents}
LABEL = {"trade": "매매", "rent": "전월세"}

KST = ZoneInfo("Asia/Seoul")
RETRY_PAUSE = 30   # 실패한 칸을 다시 부르기 전 쉬는 초


def default_months(today: date) -> list[str]:
    prev = date(today.year - (today.month == 1), 12 if today.month == 1 else today.month - 1, 1)
    return [today.strftime("%Y%m"), prev.strftime("%Y%m")]


RECHECK_FROM, RECHECK_SPAN = 2, 10   # 🔧 2~11개월 전, 10일 주기


def recheck_month(today: date) -> str:
    """해제 재확인용으로 오늘 더 받을 지난달(2~11개월 전 중 하나, 날짜마다 돌아감)."""
    k = RECHECK_FROM + today.toordinal() % RECHECK_SPAN
    y, m = today.year, today.month - k
    while m < 1:
        y, m = y - 1, m + 12
    return f"{y}{m:02d}"


def parse_months(spec: str) -> list[str]:
    """'202609' | '202608,202609' | '202001-202512'"""
    out: list[str] = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            y, m = int(a[:4]), int(a[4:])
            while (y, m) <= (int(b[:4]), int(b[4:])):
                out.append(f"{y}{m:02d}")
                y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        else:
            out.append(part)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--regions", default="sudogwon", help="sudogwon | seoul | gyeonggi | incheon | 5자리 코드 쉼표 목록")
    ap.add_argument("--months", help="기본: KST 기준 당월·전월 (매매는 해제 재확인용 지난달 하나 더)")
    ap.add_argument("--kinds", default="trade,rent", help="trade,rent 중 쉼표 목록")
    ap.add_argument("--skip-done", action="store_true", help="snapshot_runs 에 이미 있는 칸은 건너뛴다 (과거 이력 이어받기)")
    ap.add_argument("--db", choices=["api", "psql"], help="기본: HC_DB_BACKEND 또는 api")
    ap.add_argument("--bootstrap", action="store_true", help="first_seen_date 를 NULL 로 (과거 이력 적재용)")
    ap.add_argument("--dry-run", action="store_true", help="API 만 받고 DB 에 쓰지 않는다")
    ap.add_argument("--today", help="테스트용 기준일 YYYY-MM-DD")
    a = ap.parse_args(argv)

    today = date.fromisoformat(a.today) if a.today else datetime.now(KST).date()
    months = parse_months(a.months) if a.months else default_months(today)
    regions = select_regions(a.regions)
    kinds = [KINDS[k.strip()] for k in a.kinds.split(",")]
    db = None if a.dry_run else connect(a.db, keep=True)   # 2026-12-05: psql 하나를 계속(칸마다 새 접속 3~4번이 하루 수십 분)
    print(f"[daily] today={today} kinds={[k.name for k in kinds]} regions={len(regions)} "
          f"months={months[0]}..{months[-1]}({len(months)}){'' if a.months else ' +매매 재확인 ' + recheck_month(today)} "
          f"dry_run={a.dry_run} skip_done={a.skip_done}")

    failures = skipped = 0
    failed: list = []   # 처음 실패한 칸 (kind, 시군구, 월)
    totals = {"rows": 0, "registered": 0, "cancelled": 0, "disappeared": 0}
    t0 = time.monotonic()
    t_api = t_wait = t_db = 0.0   # API: 받기에 든 시간 합, 대기: DB 쪽이 API 를 기다린 시간, DB: 반영에 든 시간
    cells = []
    for kind in kinds:
        kmonths = months + ([recheck_month(today)] if not a.months and kind.name == "trade" else [])
        done = done_cells(db, kind, regions, kmonths) if (db is not None and a.skip_done) else set()
        skipped += sum((c, m) in done for c in regions for m in kmonths)
        cells += [(kind, c, m) for c in regions for m in kmonths if (c, m) not in done]

    def fetch(kind, code, ym):
        t = time.monotonic()
        rows = FETCH[kind.name](code, ym)
        return rows, time.monotonic() - t

    # 2026-12-06: 다음 칸을 미리 받아 둔다(받는 스레드 1개 = API 는 지금처럼 한 번에 하나, 차례도 같다).
    # 앞 칸을 DB 에 쓰는 동안 뒤 칸을 받으므로 하루 시간이 'API + DB' 에서 대략 'DB' 로 준다.
    pool = ThreadPoolExecutor(max_workers=1)
    ahead: deque = deque()
    nxt = 0
    boots: dict[str, BootState] = {}
    try:
        for kind, code, ym in cells:
            while nxt < len(cells) and len(ahead) < 3:
                ahead.append(pool.submit(fetch, *cells[nxt]))
                nxt += 1
            fut = ahead.popleft()
            tag = f"  {LABEL[kind.name]} {code} {REGIONS[code]} {ym}:"
            try:
                t1 = time.monotonic()
                rows, dt = fut.result()
                t2 = time.monotonic()
                t_wait += t2 - t1
                t_api += dt
                totals["rows"] += len(rows)
                if db is None:
                    print(f"{tag} {len(rows)}건 (dry-run)")
                    continue
                if not a.bootstrap and kind.name not in boots:
                    boots[kind.name] = BootState(db, kind, regions, sorted({m for k, _, m in cells if k is kind}), today)
                boot = a.bootstrap or boots[kind.name](code, ym)
                extra = complexes_sql(rows, today) if kind.name == "trade" else ""   # 단지 속성 (K-apt 연결용), 같은 트랜잭션
                ev = apply_snapshot_pg(db, code, ym, rows, today, boot, kind, extra)
                if not a.bootstrap:
                    boots[kind.name].mark(code, ym)
                t_db += time.monotonic() - t2
                c = {k: sum(e.event == k for e in ev) for k in ("registered", "cancelled", "disappeared")}
                for k, v in c.items():
                    totals[k] += v
                print(f"{tag} {len(rows)}건 신규{c['registered']} 해제{c['cancelled']} "
                      f"사라짐{c['disappeared']}{' [bootstrap]' if boot else ''}")
            except QuotaExceeded as e:
                print(f"{tag} {stop_why(e)}로 중단: {e}", file=sys.stderr)
                print(f"[daily] stopped in {time.monotonic() - t0:.0f}s totals={totals} failures={failures}")
                return 2
            except (ApiError, DbError) as e:
                failed.append((kind, code, ym))
                print(f"{tag} 실패 {e}", file=sys.stderr)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    # 2026-12-08: 실패한 칸은 끝에 한 번 더(서버 일시 오류가 몰릴 때). 그래도 실패면 failures 로 센다
    if failed and db is not None:
        time.sleep(RETRY_PAUSE)
        print(f"[daily] 실패 {len(failed)}칸 다시")
    for kind, code, ym in (failed if db is not None else []):
        tag = f"  {LABEL[kind.name]} {code} {REGIONS[code]} {ym} (다시):"
        try:
            rows = FETCH[kind.name](code, ym)
            totals["rows"] += len(rows)
            if not a.bootstrap and kind.name not in boots:   # 그 종류 첫 칸부터 실패했으면 아직 없음
                boots[kind.name] = BootState(db, kind, regions, sorted({m for k, _, m in cells if k is kind}), today)
            boot = a.bootstrap or boots[kind.name](code, ym)
            extra = complexes_sql(rows, today) if kind.name == "trade" else ""
            ev = apply_snapshot_pg(db, code, ym, rows, today, boot, kind, extra)
            if not a.bootstrap:
                boots[kind.name].mark(code, ym)
            c = {k: sum(e.event == k for e in ev) for k in ("registered", "cancelled", "disappeared")}
            for k, v in c.items():
                totals[k] += v
            print(f"{tag} {len(rows)}건 신규{c['registered']} 해제{c['cancelled']} 사라짐{c['disappeared']}")
        except QuotaExceeded as e:
            print(f"{tag} {stop_why(e)}로 중단: {e}", file=sys.stderr)
            return 2
        except (ApiError, DbError) as e:
            failures += 1
            print(f"{tag} 또 실패 {e}", file=sys.stderr)
    if db is None:
        failures = len(failed)
    print(f"[daily] done in {time.monotonic() - t0:.0f}s (API {t_api:.0f}s, API 대기 {t_wait:.0f}s, DB {t_db:.0f}s) "
          f"totals={totals} skipped={skipped} failures={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
