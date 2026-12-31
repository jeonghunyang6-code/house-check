"""collector/race.py 주변 하락 레이스 SQL. HC_TEST_PG_URL(빈 로컬 DB) 이 있을 때만."""
import os
from datetime import date
from pathlib import Path

from collector import race
from collector.db import PsqlDb, lit, select

ROOT = Path(__file__).parent.parent
URL = os.environ.get("HC_TEST_PG_URL")
T = date(2026, 12, 2)


def _db():
    db = PsqlDb(URL)
    db.query("DROP TABLE IF EXISTS deal_events, deals, complexes, kapt_complexes CASCADE;")
    for m in ("0001_deals.sql", "0093_deal_dong.sql", "0008_complexes.sql", "0022_complex_geo.sql"):
        db.query((ROOT / "db" / "migrations" / m).read_text(encoding="utf-8"))
    return db


def _deal(db, seq, d, price, ag=84, dtype="중개", floor=5, n=[0]):
    n[0] += 1
    db.query("INSERT INTO deals (deal_key, apt_seq, apt_name, region_code, contract_month, contract_date, area_m2, floor, price_10k, deal_type, is_cancelled, last_seen_date) VALUES "
             f"({lit(f'r{n[0]}')}, {lit(seq)}, 'x', '41450', {lit(d.replace('-', '')[:6])}, {lit(date.fromisoformat(d))}, {ag + 0.9}, {floor}, {price}, {lit(dtype)}, FALSE, {lit(T)});")


def test_race_sql():
    if not URL:
        return
    db = _db()
    db.query("INSERT INTO kapt_complexes (kapt_code, kapt_name, region_code, households, listed_at) VALUES ('KA', 'a', '41450', 1500, '2026-10-01'), ('KS', 's', '41450', 100, '2026-10-01');")
    db.query("INSERT INTO complexes (apt_seq, apt_name, region_code, umd_name, kapt_code, updated_at, lat, lng) VALUES "
             "('A', 'a', '41450', '망월동', 'KA', '2026-10-01', 37.56, 127.19), ('S', 's', '41450', '망월동', 'KS', '2026-10-01', 37.56, 127.19);")
    # A 84㎡: 2년 안 최고 14억(1층 15억은 빼고, 직거래 16억도 빼고), 최근 12억 → −14.3%. 59㎡: 최고 10억 → 최근 10.5억 +5% → 84 가 남음
    _deal(db, "A", "2025-06-01", 140000); _deal(db, "A", "2025-07-01", 150000, floor=1); _deal(db, "A", "2025-08-01", 160000, dtype="직거래")
    _deal(db, "A", "2026-10-20", 120000)
    _deal(db, "A", "2025-05-01", 100000, ag=59); _deal(db, "A", "2026-11-01", 105000, ag=59)
    _deal(db, "S", "2025-05-01", 100000); _deal(db, "S", "2026-11-01", 90000)        # 100세대 → 뺌
    # 앞 거래 2건 가운데 값의 65% 미만(지분만 판 신고로 추정)은 최근 값으로 쓰지 않는다(2026-12-30)
    _deal(db, "A", "2026-11-20", 60000)
    m = race.rows_to_map(select(db, race.sql(T)))
    assert {k: sorted(v) for k, v in m.items()} == {"A": [[59, 5.0, 100000, "2505", 105000, "261101"], [84, -14.3, 140000, "2506", 120000, "261020"]]}


def test_rows_keep_each_size():
    row = lambda s, ag: {"apt_seq": s, "area_group": ag, "hp": 100, "hd": "2501", "lp": 90, "ld": "260101"}
    m = race.rows_to_map([row("A", 59), row("A", 84), row("B", 59)])
    assert m == {"A": [[59, -10.0, 100, "2501", 90, "260101"], [84, -10.0, 100, "2501", 90, "260101"]], "B": [[59, -10.0, 100, "2501", 90, "260101"]]}
