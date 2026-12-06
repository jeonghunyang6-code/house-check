import os
import tempfile
from datetime import date
from pathlib import Path

from collector.archive import LocalDirStore, asset_name, decode, encode, merge
from collector.db import PsqlDb, select
from collector.pg_store import RENT, apply_snapshot_pg
from collector.rent_stats import rent_to_row, summarize
from collector.snapshot import keyed
from collector.sources.molit import parse_rent_page
from jobs.rent_archive import backfill, daily, iter_sums, region_rows, roll_sums, sum_cutoff, sum_name

ROOT = Path(__file__).parent.parent
RENT_XML = (Path(__file__).parent / "fixtures" / "molit_rent_sample.xml").read_text(encoding="utf-8")
URL = os.environ.get("HC_TEST_PG_URL")


def _rents():
    return parse_rent_page(RENT_XML)[0]


def _rows(region="11680", month="202609"):
    return [rent_to_row(k, region, month, x) for k, x in keyed(_rents()).items()]


def test_encode_decode_roundtrip_and_deterministic():
    rows = _rows()
    data = encode(rows)
    assert data == encode(rows)  # mtime=0
    back = decode(data)
    assert len(back) == len(rows) and back[0]["rent_key"] == rows[0]["rent_key"]
    assert {r["used_renewal_right"] for r in back} <= {"0", "1"}


def test_merge_replaces_only_given_regions():
    a, b = _rows("11680"), _rows("11710")
    for r in b:
        r["rent_key"] = r["rent_key"].replace("11680-", "11710-")
    both = merge([], a + b, {"11680", "11710"})
    again = merge(both, a[:2], {"11680"})
    assert sum(r["region_code"] == "11680" for r in again) == 2
    assert sum(r["region_code"] == "11710" for r in again) == len(b)


def test_summarize_counts():
    s = summarize(_rows())
    assert sum(x["n_jeonse"] + x["n_wolse"] for x in s) == 5
    assert sum(x["n_type_blank"] for x in s) == 1
    assert sum(x["n_renewal_right_used"] for x in s) >= 1
    for x in s:
        assert (x["jeonse_median_10k"] is None) == (x["n_jeonse"] == 0)
    gone = _rows()
    gone[0]["disappeared"] = True
    assert sum(x["n_jeonse"] + x["n_wolse"] for x in summarize(gone)) == 4


def _db():
    db = PsqlDb(URL)
    db.query("DROP TABLE IF EXISTS deal_events, deals, rent_events, rents, snapshot_runs, rent_monthly, "
             "archive_cells, rent_j24, rent_region_month CASCADE;")
    for m in ("0001_deals.sql", "0093_deal_dong.sql", "0005_snapshot_runs.sql", "0006_rents.sql", "0007_rent_archive.sql",
              "0038_archive_recheck.sql", "0053_rent_region_month.sql"):
        db.query((ROOT / "db" / "migrations" / m).read_text(encoding="utf-8"))
    return db


def test_backfill_writes_file_and_summary_then_skips():
    if not URL:
        return
    db, store = _db(), LocalDirStore(tempfile.mkdtemp())
    calls = []

    def fake_fetch(code, month):
        calls.append((code, month))
        return _rents()

    assert backfill(db, store, ["11680"], ["202301", "202302"], date(2026, 10, 12), fetch=fake_fetch) == 0
    assert len(decode(store.get(asset_name("rent", "202301")))) == 5
    cells = select(db, "SELECT contract_month, n_rows, source FROM archive_cells ORDER BY 1")
    assert [(c["contract_month"], c["n_rows"], c["source"]) for c in cells] == \
           [("202301", 5, "api_backfill"), ("202302", 5, "api_backfill")]
    # 202301 은 17개월보다 오래돼 단지 요약은 DB 가 아니라 rentsum 파일, 지역 합계만 DB
    assert select(db, "SELECT count(*) AS n FROM rent_monthly")[0]["n"] == 0
    assert select(db, "SELECT sum(n_jeonse + n_wolse) AS n FROM rent_region_month WHERE contract_month = '202301'")[0]["n"] == 5
    sums = decode(store.get(sum_name("11680")))
    assert {r["contract_month"] for r in sums} == {"202301", "202302"}
    assert sum(int(r["n_jeonse"]) + int(r["n_wolse"]) for r in sums if r["contract_month"] == "202301") == 5
    assert select(db, "SELECT count(*) AS n FROM rents")[0]["n"] == 0  # 과거 이력은 DB 원본에 넣지 않는다
    calls.clear()
    assert backfill(db, store, ["11680"], ["202301", "202302"], date(2026, 10, 12), fetch=fake_fetch) == 0
    assert calls == []  # 이미 보관한 칸은 건너뛴다


def test_daily_rolls_old_month_to_file_and_deletes():
    if not URL:
        return
    db, store = _db(), LocalDirStore(tempfile.mkdtemp())
    rents = _rents()
    apply_snapshot_pg(db, "11680", "202609", rents[:3], date(2026, 10, 11), True, kind=RENT)
    apply_snapshot_pg(db, "11680", "202609", rents, date(2026, 10, 12), False, kind=RENT)  # 2건 신규 등록
    # 10월 중: 202609 는 일일 범위 → 요약만 갱신, DB 원본 유지
    assert daily(db, store, date(2026, 10, 12)) == 0
    assert select(db, "SELECT count(*) AS n FROM rents")[0]["n"] == 5
    assert select(db, "SELECT sum(n_jeonse + n_wolse) AS n FROM rent_monthly")[0]["n"] == 5
    assert store.get(asset_name("rent", "202609")) is None
    # 11월: 202609 가 범위를 벗어남 → 파일로 옮기고 DB 에서 삭제. 등록일(first_seen)도 파일에 남는다
    assert daily(db, store, date(2026, 11, 3)) == 0
    assert select(db, "SELECT count(*) AS n FROM rents")[0]["n"] == 0
    assert select(db, "SELECT count(*) AS n FROM rent_events")[0]["n"] == 0
    f = decode(store.get(asset_name("rent", "202609")))
    assert len(f) == 5 and sum(r["first_seen_date"] == "2026-10-12" for r in f) == 2
    assert select(db, "SELECT source FROM archive_cells")[0]["source"] == "db_rollover"
    assert select(db, "SELECT sum(n_jeonse + n_wolse) AS n FROM rent_monthly")[0]["n"] == 5
    assert daily(db, store, date(2026, 11, 4)) == 0  # 다시 돌려도 문제없다


def test_recheck_rows_keeps_first_seen_adds_late_and_marks_gone():
    from jobs.rent_archive import recheck_rows
    rents = _rents()
    old = [rent_to_row(k, "11680", "202601", x, "2026-01-20", "2026-02-28") for k, x in keyed(rents[:4]).items()]
    got = rents[1:]  # 첫 건은 빠지고 마지막 건은 늦게 들어옴
    rows, added, gone = recheck_rows(old, got, "11680", "202601", date(2026, 10, 18))
    assert (added, gone) == (1, 1) and len(rows) == 6 - 1
    by = {r["rent_key"]: r for r in rows}
    assert sum(r["disappeared"] is True for r in rows) == 1
    assert sum(r["first_seen_date"] == "2026-10-18" for r in rows) == 1
    assert sum(r["first_seen_date"] == "2026-01-20" for r in by.values()) == 4
    again, a2, g2 = recheck_rows(rows, got, "11680", "202601", date(2026, 10, 28))
    assert (a2, g2) == (0, 0) and len(again) == len(rows)


def test_recheck_updates_file_and_summary():
    if not URL:
        return
    from jobs.daily import recheck_month
    from jobs.rent_archive import recheck
    db, store = _db(), LocalDirStore(tempfile.mkdtemp())
    today = date(2026, 10, 18)
    m = recheck_month(today)
    rents = _rents()
    assert backfill(db, store, ["11680"], [m], today, fetch=lambda c, mm: rents[:3]) == 0
    assert recheck(db, store, today, fetch=lambda c, mm: rents) == 0
    f = decode(store.get(asset_name("rent", m)))
    assert len(f) == 5 and sum(r["first_seen_date"] == "2026-10-18" for r in f) == 2
    assert select(db, "SELECT sum(n_jeonse + n_wolse) AS n FROM rent_monthly")[0]["n"] == 5
    assert select(db, "SELECT source FROM archive_cells")[0]["source"] == "recheck"
    assert recheck(db, store, today, fetch=lambda c, mm: []) == 0  # 빈 응답은 기존 유지
    assert len(decode(store.get(asset_name("rent", m)))) == 5


def test_j24_months_and_rows():
    from jobs.rent_archive import j24_months, j24_rows
    assert j24_months(date(2026, 10, 18)) == ["202409", "202410", "202411"]
    assert j24_months(date(2026, 1, 3)) == ["202312", "202401", "202402"]
    rows = _rows()
    out = j24_rows(rows)
    jeonse = [r for r in rows if int(r["monthly_rent_10k"]) == 0]
    assert sum(x["n"] for x in out) == len(jeonse)
    gone = [dict(r, disappeared="1") if r is jeonse[0] else r for r in rows]
    assert sum(x["n"] for x in j24_rows(gone)) == len(jeonse) - 1


def test_refresh_j24_writes_table():
    if not URL:
        return
    from jobs.rent_archive import refresh_j24
    db, store = _db(), LocalDirStore(tempfile.mkdtemp())
    db.query((ROOT / "db" / "migrations" / "0039_rent_j24.sql").read_text(encoding="utf-8").split("ALTER TABLE complex_metrics")[0])
    today = date(2026, 10, 18)
    assert refresh_j24(db, store, today) == 0          # 파일 없음 → 건너뜀
    for m in ("202409", "202410", "202411"):
        store.put(asset_name("rent", m), encode(_rows(month=m)))
    assert refresh_j24(db, store, today) == 0
    got = select(db, "SELECT sum(n) AS n, min(from_month) AS fm, max(to_month) AS tm FROM rent_j24")[0]
    assert (got["fm"], got["tm"]) == ("202409", "202411") and got["n"] > 0


def test_sum_cutoff_and_region_rows():
    assert sum_cutoff(date(2026, 10, 19)) == "202506" and sum_cutoff(date(2026, 1, 5)) == "202409"
    other = [dict(r, apt_seq="11710-" + r["apt_seq"]) for r in _rows("11710", "202609")]
    sums = summarize(_rows("11680", "202609") + other)
    rr = region_rows(sums)
    assert [r["region_code"] for r in rr] == ["11680", "11710"]
    assert rr[0]["n_jeonse"] + rr[0]["n_wolse"] == 5 and rr[0]["n_jeonse_new"] + rr[0]["n_jeonse_renew"] <= rr[0]["n_jeonse"]


def test_roll_sums_moves_old_months_to_files():
    if not URL:
        return
    db, store = _db(), LocalDirStore(tempfile.mkdtemp())
    from jobs.rent_archive import SUMMARY_COLUMNS, summary_sql
    for m in ("202504", "202505", "202506"):
        db.query("\n".join(["BEGIN;", *summary_sql(m, ["11680"], summarize(_rows("11680", m))), "COMMIT;"]))
    store.put(sum_name("11680"), encode([{c: "x" if c == "apt_name" else "1" for c in SUMMARY_COLUMNS} | {"contract_month": "202001", "apt_seq": "old", "area_group": "84"}],
                                        SUMMARY_COLUMNS))
    assert roll_sums(db, store, date(2026, 10, 19)) == 0           # 202506 부터 남긴다
    assert [r["m"] for r in select(db, "SELECT DISTINCT contract_month AS m FROM rent_monthly")] == ["202506"]
    f = list(iter_sums(store, ["11680", "11710"]))
    assert {r["contract_month"] for r in f} == {"202001", "202504", "202505"}   # 있던 달은 그대로, 옮긴 달 추가
    assert list(iter_sums(store, ["11680"], "202505"))[0]["contract_month"] == "202505"
    assert select(db, "SELECT count(*) AS n FROM rent_region_month")[0]["n"] == 3   # 지역 합계는 DB 에 계속
    assert roll_sums(db, store, date(2026, 10, 19)) == 0           # 옮길 것 없음


def test_fetch_retry_only_5xx():
    """2026-11-10: 공공데이터포털 HTTP 500 → 30초 쉬고 한 번 더. 그 밖 오류는 그대로."""
    from collector.sources.molit import ApiError
    from jobs.rent_archive import fetch_retry
    calls, waits = [], []

    def flaky(c, m):
        calls.append(c)
        if len(calls) == 1:
            raise ApiError("HTTP 500")
        return ["ok"]
    assert fetch_retry(flaky, "11680", "202609", waits.append) == ["ok"] and len(calls) == 2 and waits == [30]

    def bad(c, m):
        raise ApiError("HTTP 400")
    try:
        fetch_retry(bad, "11680", "202609", waits.append)
        assert False
    except ApiError as e:
        assert str(e) == "HTTP 400" and waits == [30]      # 4xx 는 다시 안 함


def test_summary_sql_rewrites_only_changed():
    """2026-11-21: 같은 달을 다시 계산해도 값이 같은 행은 다시 쓰지 않고(빈 자리 X), 없어진 단지는 지우고, 바뀐 단지만 고친다."""
    if not URL:
        return
    db = _db()
    from jobs.rent_archive import summary_sql
    rows = _rows("11680", "202609")
    run = (lambda rs: db.query("\n".join(["BEGIN;", *summary_sql("202609", ["11680"], summarize(rs)), "COMMIT;"])))
    run(rows)
    xmin = lambda: {(r["apt_seq"], r["area_group"]): r["x"] for r in select(db, "SELECT apt_seq, area_group, xmin::text AS x FROM rent_monthly")}
    a = xmin()
    run(rows)
    assert xmin() == a
    keys = sorted(a)
    gone = keys[0]
    run([r for r in rows if r["apt_seq"] != gone[0]])                 # 한 단지가 빠짐
    b = xmin()
    assert all(k[0] != gone[0] for k in b) and b and all(b[k] == a[k] for k in b)


def test_summary_sql_many_complexes():
    """2026-11-22: 없어진 단지 지우기를 (apt_seq, area_group) NOT IN (수천 개)로 쓰니 'stack depth limit exceeded'로 매일 작업이 실패.
    한 달·여러 시군구 요약이 단지 수천 개여도 돌아야 한다."""
    if not URL:
        return
    db = _db()
    from jobs.rent_archive import summary_sql
    base = summarize(_rows("11680", "202609"))[0]
    many = [{**base, "apt_seq": f"11680-{9000 + i}"} for i in range(20000)]
    db.query("\n".join(["BEGIN;", *summary_sql("202609", ["11680"], many), "COMMIT;"]))
    assert select(db, "SELECT count(*) AS n FROM rent_monthly WHERE contract_month = '202609'")[0]["n"] == 20000
    db.query("\n".join(["BEGIN;", *summary_sql("202609", ["11680"], many[:15000]), "COMMIT;"]))   # 5천 개가 빠짐
    assert select(db, "SELECT count(*) AS n FROM rent_monthly WHERE contract_month = '202609'")[0]["n"] == 15000
