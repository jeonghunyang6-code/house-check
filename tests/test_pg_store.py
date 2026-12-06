"""Postgres 판 스냅샷 반영 통합 테스트. HC_TEST_PG_URL(빈 로컬 DB) 이 있을 때만 돈다.

    HC_TEST_PG_URL=postgresql://postgres@/postgres?host=/sock&port=55432 pytest tests/test_pg_store.py
"""
import os
from dataclasses import replace
from datetime import date
from pathlib import Path

from collector.db import PsqlDb, lit, select
from collector.pg_store import RENT, apply_snapshot_pg, done_cells, should_bootstrap
from collector.snapshot import apply_snapshot, open_store
from collector.sources.molit import parse_rent_page, parse_trade_page

ROOT = Path(__file__).parent.parent
XML = (Path(__file__).parent / "fixtures" / "molit_trade_sample.xml").read_text(encoding="utf-8")
RENT_XML = (Path(__file__).parent / "fixtures" / "molit_rent_sample.xml").read_text(encoding="utf-8")
URL = os.environ.get("HC_TEST_PG_URL")


def _db():
    db = PsqlDb(URL)
    db.query("DROP TABLE IF EXISTS deal_events, deals, rent_events, rents, snapshot_runs, rent_monthly, archive_cells CASCADE;")
    for m in ("0001_deals.sql", "0093_deal_dong.sql", "0005_snapshot_runs.sql", "0006_rents.sql", "0007_rent_archive.sql"):
        db.query((ROOT / "db" / "migrations" / m).read_text(encoding="utf-8"))
    return db


def test_lit_quotes_and_types():
    assert lit("O'Neil") == "'O''Neil'"
    assert lit(None) == "NULL" and lit(True) == "TRUE" and lit(3) == "3"
    assert lit(date(2026, 1, 2)) == "'2026-01-02'::date"


def test_pg_matches_sqlite_events_and_state():
    if not URL:
        return
    deals, _ = parse_trade_page(XML)
    base = [d for d in deals if not d.is_cancelled]
    victim = base[0]
    steps = [
        (base[:2], date(2026, 10, 11), True),
        (base, date(2026, 10, 12), False),
        ([replace(victim, is_cancelled=True, cancel_date=date(2026, 10, 12))] + base[1:], date(2026, 10, 13), False),
        (base[1:], date(2026, 10, 14), False),
        (base[1:], date(2026, 10, 15), False),
        (deals, date(2026, 10, 16), False),
    ]
    db, con = _db(), open_store()
    for snap, day, boot in steps:
        e_pg = apply_snapshot_pg(db, "11680", "202608", snap, day, boot)
        e_lite = apply_snapshot(con, "11680", "202608", snap, day, boot)
        assert e_pg == e_lite, day
    pg = select(db, "SELECT deal_key, is_cancelled, disappeared, first_seen_date::text AS f, last_seen_date::text AS l "
                    "FROM deals ORDER BY deal_key")
    lite = con.execute("SELECT deal_key, is_cancelled, disappeared, first_seen_date, last_seen_date FROM deals "
                       "ORDER BY deal_key").fetchall()
    assert [(r["deal_key"], r["is_cancelled"], r["disappeared"], r["f"], r["l"]) for r in pg] == \
           [(k, bool(c), bool(d), f, l) for k, c, d, f, l in lite]
    n_ev = select(db, "SELECT count(*) AS n FROM deal_events")[0]["n"]
    assert n_ev == con.execute("SELECT count(*) FROM deal_events").fetchone()[0]
    runs = select(db, "SELECT run_date::text AS d, n_deals, bootstrap FROM snapshot_runs ORDER BY run_date")
    assert [r["d"] for r in runs] == [s[1].isoformat() for s in steps] and runs[0]["bootstrap"] is True


def test_bootstrap_rule():
    if not URL:
        return
    db = _db()
    deals, _ = parse_trade_page(XML)
    assert should_bootstrap(db, "11680", "202609", date(2026, 10, 11))          # 처음
    apply_snapshot_pg(db, "11680", "202609", deals, date(2026, 10, 11), True)
    assert not should_bootstrap(db, "11680", "202609", date(2026, 10, 12))      # 이미 받은 칸
    assert not should_bootstrap(db, "11680", "202610", date(2026, 10, 12))      # 새 칸이지만 어제 받음 → 정상
    assert should_bootstrap(db, "11680", "202610", date(2026, 10, 20))          # 오래 끊겼다 재개 → bootstrap
    assert should_bootstrap(db, "11710", "202609", date(2026, 10, 12))          # 다른 시군구 처음
    # 같은 시군구의 한 달만 실패해 빠진 경우: 다음 날 그 칸은 놓친 칸이므로 bootstrap (신규 등록으로 몰아 찍지 않는다)
    apply_snapshot_pg(db, "11680", "202610", [], date(2026, 10, 12), False)
    assert should_bootstrap(db, "11680", "202608", date(2026, 10, 13))
    assert not should_bootstrap(db, "11680", "202611", date(2026, 10, 13))      # 마지막 달보다 새 달 + 어제 수집 → 정상


def test_rent_snapshot_and_kind_separation():
    if not URL:
        return
    db = _db()
    rents, _ = parse_rent_page(RENT_XML)
    assert apply_snapshot_pg(db, "11680", "202609", rents[:3], date(2026, 10, 11), True, kind=RENT) == []
    ev = apply_snapshot_pg(db, "11680", "202609", rents[1:], date(2026, 10, 12), False, kind=RENT)
    assert sorted(e.event for e in ev) == ["disappeared", "registered", "registered"]
    row = select(db, "SELECT contract_type, used_renewal_right, term_start::text AS ts, pre_deposit_10k "
                     "FROM rents WHERE used_renewal_right")[0]
    assert row["contract_type"] == "갱신" and row["ts"] and row["pre_deposit_10k"]
    assert select(db, "SELECT count(*) AS n FROM rents WHERE contract_type IS NULL")[0]["n"] == 1
    # 매매와 전월세의 수집 기록은 서로 섞이지 않는다
    assert should_bootstrap(db, "11680", "202609", date(2026, 10, 12))
    assert done_cells(db, RENT, ["11680", "11710"], ["202609", "202608"]) == {("11680", "202609")}


def test_all_null_dates_in_update_batch():
    """2026-10-12 Actions 실패 재현: 당월 거래는 등기일이 전부 비어 있어 VALUES 의 NULL 열이 text 로 추론됐다."""
    if not URL:
        return
    db = _db()
    deals, _ = parse_trade_page(XML)
    fresh = [replace(d, rgst_date=None, is_cancelled=False, cancel_date=None) for d in deals]
    apply_snapshot_pg(db, "11680", "202610", fresh, date(2026, 10, 11), True)
    apply_snapshot_pg(db, "11680", "202610", fresh, date(2026, 10, 12), False)       # 전부 seen_again, 등기일 전부 NULL
    gone = [replace(fresh[0], is_cancelled=True, cancel_date=None)] + fresh[1:]      # 해제일 없는 해제
    ev = apply_snapshot_pg(db, "11680", "202610", gone, date(2026, 10, 13), False)
    assert [e.event for e in ev] == ["cancelled"]


def test_cross_region_duplicate_is_skipped():
    """2026-10-12 backfill 실패 재현: 경계 단지 거래가 동작구(11590)·관악구(11620) 응답에 모두 실린다."""
    if not URL:
        return
    db = _db()
    deals, _ = parse_trade_page(XML)
    apply_snapshot_pg(db, "11590", "202608", deals[:2], date(2026, 10, 12), True)
    apply_snapshot_pg(db, "11620", "202608", deals, date(2026, 10, 12), True)   # 앞 2건은 이미 동작구에 있음
    assert select(db, "SELECT count(*) AS n FROM deals")[0]["n"] == len(deals)
    assert select(db, "SELECT count(*) AS n FROM deals WHERE region_code = '11620'")[0]["n"] == len(deals) - 2
    runs = select(db, "SELECT region_code, n_deals FROM snapshot_runs ORDER BY 1")
    assert [(r["region_code"], r["n_deals"]) for r in runs] == [("11590", 2), ("11620", len(deals) - 2)]
    # 다음 날 같은 응답이 와도 관악구 칸에서 그 2건을 '사라짐'으로 잡지 않는다
    assert apply_snapshot_pg(db, "11620", "202608", deals, date(2026, 10, 13), False) == []


def test_seen_again_rows_are_not_rewritten():
    """2026-11-19: 매일 같은 거래를 last_seen_date 만 바꿔 다시 써서 DB 가 부풀었다 → 바뀐 행(다시 나타남·등기일)만 고쳐 쓴다."""
    if not URL:
        return
    db = _db()
    deals, _ = parse_trade_page(XML)
    base = [replace(d, is_cancelled=False, cancel_date=None) for d in deals]
    xmin = lambda: {r["deal_key"]: r["x"] for r in select(db, "SELECT deal_key, xmin::text AS x FROM deals")}
    apply_snapshot_pg(db, "11680", "202608", base, date(2026, 10, 11), True)
    a = xmin()
    apply_snapshot_pg(db, "11680", "202608", base, date(2026, 10, 12), False)          # 똑같은 응답
    assert xmin() == a
    moved = [replace(base[0], rgst_date=date(2026, 10, 12))] + base[1:]                 # 등기일만 생김
    apply_snapshot_pg(db, "11680", "202608", moved, date(2026, 10, 13), False)
    b = xmin()
    assert sum(a[k] != b[k] for k in a) == (0 if base[0].rgst_date == date(2026, 10, 12) else 1)
    apply_snapshot_pg(db, "11680", "202608", moved[1:], date(2026, 10, 14), False)      # 하나 사라짐
    apply_snapshot_pg(db, "11680", "202608", moved, date(2026, 10, 15), False)          # 다시 나타남
    back = select(db, "SELECT disappeared, last_seen_date::text AS l FROM deals WHERE NOT disappeared ORDER BY last_seen_date DESC LIMIT 1")[0]
    assert back["l"] == "2026-10-15"
    rents, _ = parse_rent_page(RENT_XML)
    apply_snapshot_pg(db, "11680", "202609", rents, date(2026, 10, 11), True, kind=RENT)
    r0 = select(db, "SELECT count(*) AS n FROM rents WHERE last_seen_date = '2026-10-11'")[0]["n"]
    apply_snapshot_pg(db, "11680", "202609", rents, date(2026, 10, 12), False, kind=RENT)
    assert select(db, "SELECT count(*) AS n FROM rents WHERE last_seen_date = '2026-10-11'")[0]["n"] == r0 == len(rents)


def test_boot_state_matches_should_bootstrap():
    """2026-12-06: daily 는 칸마다 묻지 않고 BootState 로 한 번에 판단한다 → 칸마다 묻는 것과 같은 답이어야 한다."""
    if not URL:
        return
    from collector.pg_store import TRADE, BootState
    db = _db()
    deals, _ = parse_trade_page(XML)
    apply_snapshot_pg(db, "11680", "202609", deals, date(2026, 10, 11), True)
    apply_snapshot_pg(db, "11680", "202610", [], date(2026, 10, 12), False)
    apply_snapshot_pg(db, "11710", "202605", [], date(2026, 9, 1), True)
    regions, months = ["11680", "11710", "11740"], ["202606", "202608", "202609", "202610", "202611"]
    for day in (date(2026, 10, 12), date(2026, 10, 13), date(2026, 10, 20)):
        b = BootState(db, TRADE, regions, months, day)
        for r in regions:
            for m in months:
                assert b(r, m) == should_bootstrap(db, r, m, day), (day, r, m)
    # 칸을 반영한 뒤 mark 하면 다음 칸 판단도 DB 에 묻는 것과 같다
    day = date(2026, 10, 20)
    b = BootState(db, TRADE, regions, months, day)
    for r in regions:
        for m in months:
            boot = b(r, m)
            assert boot == should_bootstrap(db, r, m, day), (r, m)
            apply_snapshot_pg(db, r, m, [], day, boot)
            b.mark(r, m)


def test_complexes_upsert_skips_unchanged_rows():
    if not URL:
        return
    from collector.pg_store import complexes_sql
    db = _db()
    db.query("DROP TABLE IF EXISTS complexes, kapt_complexes CASCADE;")
    db.query((ROOT / "db" / "migrations" / "0008_complexes.sql").read_text(encoding="utf-8"))
    deals, _ = parse_trade_page(XML)
    xmin = lambda: {r["apt_seq"]: r["x"] for r in select(db, "SELECT apt_seq, xmin::text AS x FROM complexes")}
    # 단지 upsert 를 스냅샷 반영과 같은 트랜잭션에 싣는다
    apply_snapshot_pg(db, "11680", "202608", deals, date(2026, 10, 11), True, extra_sql=complexes_sql(deals, date(2026, 10, 11)))
    a = xmin()
    assert a
    db.query(complexes_sql(deals, date(2026, 10, 12)))                  # 같은 속성 → 다시 쓰지 않는다
    assert xmin() == a
    d0 = deals[0]
    db.query(complexes_sql([replace(d0, apt_name=d0.apt_name + "X")], date(2026, 10, 13)))
    b = xmin()
    assert sum(a[k] != b[k] for k in a) == 1


def test_apt_dong_fills_on_registration():
    """2026-12-06: 국토부 aptDong(동)은 등기 뒤 채워진다 → 저장, 나중에 채워지면 고쳐 쓴다."""
    if not URL:
        return
    db = _db()
    deals, _ = parse_trade_page(XML)
    assert [d.apt_dong for d in deals] == ["", "", "이", "101", ""]
    base = [replace(d, is_cancelled=False, cancel_date=None) for d in deals]
    apply_snapshot_pg(db, "11680", "202608", [replace(d, apt_dong="", rgst_date=None) for d in base], date(2026, 10, 11), True)
    assert select(db, "SELECT count(apt_dong) AS n FROM deals")[0]["n"] == 0
    apply_snapshot_pg(db, "11680", "202608", base, date(2026, 10, 12), False)
    got = {r["apt_seq"]: r["apt_dong"] for r in select(db, "SELECT apt_seq, apt_dong FROM deals")}
    assert got["11680-473"] == "101" and got["11680-365"] == "이" and got["11680-279"] is None
