"""H5 건축물대장 수집 (collector/bldg.py → complex_bldg, 0054). 하루 호출 한도가 있어 매일 limit 만큼, 못 받은 단지부터.

    python -m jobs.bldg --limit 4000
    python -m jobs.bldg --atch --limit 3000      # 부속 지번(여러 필지 단지) → complex_land_lot (0061)
    python -m jobs.bldg --dong --limit 3000      # 동별 층수·세대수 → complex_dong (0094). 관심·내 단지 → 최근 1년 거래 많은 순
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

from collector.bldg import fetch, fetch_atch, fetch_dongs
from collector.db import Db, DbError, connect, lit, select
from collector.sources.molit import ApiError, QuotaExceeded, stop_why

KST = ZoneInfo("Asia/Seoul")
MAX_YEAR = 2005        # 🔧 2027~28년에 20년+ (재건축 후보를 넉넉히)
FAIL_STREAK = 20
COLS = ("src", "plat_area", "vl_rat", "vl_rat_calc", "estm_area", "tot_area", "hhld", "main_bld", "land_per_hh")


def upsert_sql(rows: list[tuple[str, dict]], today: date) -> str:
    vals = ", ".join("(" + ", ".join([lit(s), *(lit(r.get(c)) for c in COLS), lit(today)]) + ")" for s, r in rows)
    return (f"INSERT INTO complex_bldg (apt_seq, {', '.join(COLS)}, fetched_at) VALUES {vals} ON CONFLICT (apt_seq) DO UPDATE SET "
            + ", ".join(f"{c} = EXCLUDED.{c}" for c in (*COLS, "fetched_at")) + ";")


def run(db: Db, limit: int, today: date, fetch=fetch) -> int:
    todo = select(db, f"""SELECT c.apt_seq, c.bjd_code, c.jibun FROM complexes c
WHERE c.build_year <= {MAX_YEAR} AND NOT EXISTS (SELECT 1 FROM complex_bldg b WHERE b.apt_seq = c.apt_seq)
ORDER BY c.build_year, c.apt_seq LIMIT {int(limit)}""")
    batch, done, streak, rc = [], 0, 0, 0
    for t in todo:
        try:
            r = fetch(t["bjd_code"], t["jibun"])
            streak = 0
        except QuotaExceeded as e:
            print(f"  {stop_why(e)}로 중단: {e}", file=sys.stderr)
            rc = 2
            break
        except ApiError as e:
            streak += 1
            print(f"  {t['apt_seq']}: 실패 {e}", file=sys.stderr)
            if streak >= FAIL_STREAK:
                print(f"  실패가 {streak}번 연달아 중단", file=sys.stderr)
                rc = 2
                break
            continue
        batch.append((t["apt_seq"], r))
        done += 1
        if len(batch) >= 200:
            db.query(upsert_sql(batch, today))
            batch.clear()
            print(f"  {done}/{len(todo)}", flush=True)
    if batch:
        db.query(upsert_sql(batch, today))
    s = select(db, f"""SELECT count(*) AS n, count(*) FILTER (WHERE src <> 'none') AS found, count(*) FILTER (WHERE plat_area > 0) AS plat,
  (SELECT count(*) FROM complexes c WHERE c.build_year <= {MAX_YEAR} AND NOT EXISTS (SELECT 1 FROM complex_bldg b WHERE b.apt_seq = c.apt_seq)) AS left
FROM complex_bldg""")[0]
    print(f"  이번 {done}곳. 전체 {s['n']}곳 중 대장 찾음 {s['found']}·대지면적 있음 {s['plat']}, 남은 단지 {s['left']}곳")
    return rc


def run_atch(db: Db, limit: int, today: date, fetch_atch=fetch_atch) -> int:
    """부속 지번 수집. 대장 대지면적이 없는(VWorld 로 채우는) 단지부터."""
    todo = select(db, f"""SELECT c.apt_seq, c.bjd_code, c.jibun FROM complexes c LEFT JOIN complex_bldg b USING (apt_seq)
WHERE c.build_year <= {MAX_YEAR} AND NOT EXISTS (SELECT 1 FROM complex_atch_done a WHERE a.apt_seq = c.apt_seq)
ORDER BY (coalesce(b.plat_area, 0) > 0), c.build_year, c.apt_seq LIMIT {int(limit)}""")
    done, streak, rc, lots, batch = 0, 0, 0, 0, []

    def flush():
        if batch:
            db.query("BEGIN;\n" + "\n".join(batch) + "\nCOMMIT;")
            batch.clear()
    for t in todo:
        try:
            ps = fetch_atch(t["bjd_code"], t["jibun"])
            streak = 0
        except QuotaExceeded as e:
            print(f"  {stop_why(e)}로 중단: {e}", file=sys.stderr)
            rc = 2
            break
        except ApiError as e:
            streak += 1
            print(f"  {t['apt_seq']}: 실패 {e}", file=sys.stderr)
            if streak >= FAIL_STREAK:
                rc = 2
                break
            continue
        if ps:
            batch.append("INSERT INTO complex_land_lot (apt_seq, pnu) VALUES " + ", ".join(f"({lit(t['apt_seq'])}, {lit(p)})" for p in sorted(ps))
                         + " ON CONFLICT DO NOTHING;")
            lots += len(ps)
        batch.append(f"INSERT INTO complex_atch_done (apt_seq, n_lots, fetched_at) VALUES ({lit(t['apt_seq'])}, {lit(None if ps is None else len(ps))}, {lit(today)}) "
                     "ON CONFLICT (apt_seq) DO UPDATE SET n_lots = EXCLUDED.n_lots, fetched_at = EXCLUDED.fetched_at;")
        done += 1
        if len(batch) >= 300:
            flush()
            print(f"  부속 지번 {done}/{len(todo)}", flush=True)
    flush()
    s = select(db, "SELECT count(*) AS n, count(*) FILTER (WHERE n_lots > 0) AS multi FROM complex_atch_done")[0]
    print(f"  부속 지번: 이번 {done}곳(필지 {lots}개). 전체 {s['n']}곳 중 부속 지번 있음 {s['multi']}곳")
    return rc


def _watched(db: Db) -> list[str]:
    """관심·내 단지(이름은 출력하지 않음)."""
    import json
    st = {r["k"]: r["v"] for r in select(db, "SELECT k, v FROM user_state WHERE k IN ('v2-watch2', 'v2-my2')")}
    jv = lambda v: json.loads(v) if isinstance(v, str) else v
    xs = [*(jv(st.get("v2-watch2")) or []), jv(st.get("v2-my2"))]
    return [x for x in xs if isinstance(x, str) and x]


def run_dong(db: Db, limit: int, today: date, fetch_dongs=fetch_dongs) -> int:
    """동별 표제부 수집. 관심·내 단지 먼저, 그다음 최근 1년 거래 많은 단지."""
    w = _watched(db)
    first = f"c.apt_seq IN ({', '.join(lit(x) for x in w)})" if w else "FALSE"
    todo = select(db, f"""SELECT c.apt_seq, c.bjd_code, c.jibun FROM complexes c
LEFT JOIN (SELECT apt_seq, count(*) AS n FROM deals WHERE contract_date >= current_date - 365 GROUP BY 1) d USING (apt_seq)
WHERE NOT EXISTS (SELECT 1 FROM complex_dong_done x WHERE x.apt_seq = c.apt_seq)
ORDER BY ({first}) DESC, coalesce(d.n, 0) DESC, c.apt_seq LIMIT {int(limit)}""")
    done, streak, rc, nd, batch = 0, 0, 0, 0, []

    def flush():
        if batch:
            db.query("BEGIN;\n" + "\n".join(batch) + "\nCOMMIT;")
            batch.clear()
    for t in todo:
        try:
            ds = fetch_dongs(t["bjd_code"], t["jibun"])
            streak = 0
        except QuotaExceeded as e:
            print(f"  {stop_why(e)}로 중단: {e}", file=sys.stderr)
            rc = 2
            break
        except ApiError as e:
            streak += 1
            print(f"  실패 {e}", file=sys.stderr)
            if streak >= FAIL_STREAK:
                rc = 2
                break
            continue
        s = lit(t["apt_seq"])
        batch.append(f"DELETE FROM complex_dong WHERE apt_seq = {s};")
        if ds:
            batch.append("INSERT INTO complex_dong (apt_seq, dong, floors, ugrnd, hhld, height) VALUES "
                         + ", ".join(f"({s}, {lit(d['dong'])}, {lit(d['floors'])}, {lit(d['ugrnd'])}, {lit(d['hhld'])}, {lit(d['height'])})" for d in ds) + ";")
            nd += len(ds)
        batch.append(f"INSERT INTO complex_dong_done (apt_seq, n_dong, fetched_at) VALUES ({s}, {lit(None if ds is None else len(ds))}, {lit(today)}) "
                     "ON CONFLICT (apt_seq) DO UPDATE SET n_dong = EXCLUDED.n_dong, fetched_at = EXCLUDED.fetched_at;")
        done += 1
        if len(batch) >= 300:
            flush()
            print(f"  동별 {done}/{len(todo)}", flush=True)
    flush()
    s = select(db, "SELECT count(*) AS n, count(*) FILTER (WHERE n_dong > 0) AS found, (SELECT count(*) FROM complexes) - count(*) AS left FROM complex_dong_done")[0]
    print(f"  동별: 이번 {done}곳(동 {nd}개, 관심·내 단지 {len(w)}곳 먼저). 전체 {s['n']}곳 중 동 찾음 {s['found']}, 남은 단지 {s['left']}곳")
    return rc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=4000)
    ap.add_argument("--atch", action="store_true", help="부속 지번만")
    ap.add_argument("--dong", action="store_true", help="동별 층수·세대수만")
    ap.add_argument("--db", choices=["api", "psql"])
    a = ap.parse_args(argv)
    t0 = time.monotonic()
    try:
        db, today = connect(a.db, keep=True), datetime.now(KST).date()   # psql 하나를 계속(2026-12-05)
        rc = run_atch(db, a.limit, today) if a.atch else run_dong(db, a.limit, today) if a.dong else run(db, a.limit, today)
    except DbError as e:
        print(f"[bldg] 실패: {e}", file=sys.stderr)
        return 1
    print(f"[bldg] done in {time.monotonic() - t0:.0f}s rc={rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
