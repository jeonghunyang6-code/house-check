"""sql/metrics.sql 통합 테스트. HC_TEST_PG_URL(빈 로컬 DB) 이 있을 때만 돈다."""
import os
from datetime import date
from pathlib import Path

from collector.db import PsqlDb, lit, select
from jobs.metrics import render

ROOT = Path(__file__).parent.parent
URL = os.environ.get("HC_TEST_PG_URL")
TODAY = date(2026, 10, 12)


def _db():
    db = PsqlDb(URL)
    db.query("DROP TABLE IF EXISTS deal_events, deals, rent_events, rents, snapshot_runs, rent_monthly, archive_cells, complex_metrics, "
             "macro_monthly, deal_anchor, deal_region_month, region_phase, market_signals, rone_weekly, rone_regions, complexes, kapt_complexes, "
             "adm_dong, adm_adjacent, lifezone, presale, ipju_plan, rent_j24, deal_y3 CASCADE;")
    for m in ("0001_deals.sql", "0093_deal_dong.sql", "0005_snapshot_runs.sql", "0006_rents.sql", "0007_rent_archive.sql", "0010_metrics.sql",
              "0009_rone_weekly.sql", "0011_market.sql", "0012_macro.sql", "0013_macro_annual.sql", "0014_complex_phase.sql", "0015_quadrant_strength.sql",
              "0016_reverse_real.sql", "0008_complexes.sql", "0019_deal_anchor.sql", "0020_turnover_e3.sql",
              "0022_complex_geo.sql", "0023_adm_dong.sql", "0030_lifezone.sql", "0031_e2.sql", "0032_e4_e5_e7.sql", "0034_presale.sql", "0035_presale_total.sql", "0037_ipju_plan.sql",
              "0039_rent_j24.sql", "0040_ref_spread.sql", "0047_d4_a5.sql", "0051_c6_band.sql", "0064_complex_region_phase.sql",
              "0081_deal_bulk_days.sql", "0090_deal_y3.sql", "0099_jeonse_window.sql"):
        db.query((ROOT / "db" / "migrations" / m).read_text(encoding="utf-8"))
    return db


def _deal(db, seq, d, price, dtype="중개", cancelled=False, n=[0], area=84.9, floor=5):
    n[0] += 1
    db.query("INSERT INTO deals (deal_key, apt_seq, apt_name, region_code, contract_month, contract_date, area_m2, floor, "
             "price_10k, deal_type, is_cancelled, last_seen_date) VALUES "
             f"({lit(f'k{n[0]}')}, {lit(seq)}, 'x', '11680', {lit(d.replace('-', '')[:6])}, {lit(date.fromisoformat(d))}, {area}, {floor}, "
             f"{price}, {lit(dtype)}, {lit(cancelled)}, {lit(TODAY)});")


def test_metrics_end_to_end():
    if not URL:
        return
    db = _db()
    # A: 2021 전고점 15억, 2023 저점 10억, 최근 60일 16·17·18억 → 기준 17억, 신고가 돌파
    for d in ("2021-06-05", "2021-06-20", "2021-07-10"):
        _deal(db, "A", d, 150000)
    _deal(db, "A", "2023-01-15", 100000)
    _deal(db, "A", "2026-09-01", 160000); _deal(db, "A", "2026-09-10", 170000); _deal(db, "A", "2026-10-01", 180000)
    _deal(db, "A", "2026-10-02", 999999, dtype="직거래")             # 직거래는 무시
    _deal(db, "A", "2026-10-03", 990000, cancelled=True)            # 해제도 무시
    _deal(db, "A", "2026-10-04", 100000, floor=1)                    # 1층은 기준 시세에서 빼고 거래 수에는 넣는다
    db.query("INSERT INTO rent_monthly VALUES ('A', 84, '202610', '11680', 'x', 3, 81000, 2, 90000, 1, 0, NULL, NULL, 0, 0);")
    # 전세 기준은 rent_monthly 가 아니라 원본 rents 의 실제 중앙값: 신규 79,000·81,000 → 80,000 (갱신·월세·사라짐 제외)
    for i, (dep, rent, typ, gone) in enumerate([(79000, 0, '신규', False), (81000, 0, '신규', False), (95000, 0, '갱신', False),
                                                (30000, 100, '신규', False), (10000, 0, '신규', True)]):
        db.query("INSERT INTO rents (rent_key, apt_seq, apt_name, region_code, contract_month, contract_date, area_m2, "
                 "deposit_10k, monthly_rent_10k, contract_type, used_renewal_right, last_seen_date, disappeared) "
                 f"VALUES ('r{i}', 'A', 'x', '11680', '202610', '2026-10-0{i + 1}', 84.9, {dep}, {rent}, '{typ}', FALSE, "
                 f"'2026-10-10', {gone});")
    # D3 2년 전 전세: A 는 보관 파일 실제 중앙값(rent_j24) 85,000(3건), 근사(rent_monthly) 70,000 보다 우선. C 는 근사만
    db.query("INSERT INTO rent_j24 VALUES ('A', 84, '202409', '202411', 3, 85000), ('A', 59, '202312', '202402', 5, 1);")
    db.query("INSERT INTO rent_monthly VALUES ('A', 84, '202410', '11680', 'x', 4, 70000, 0, NULL, 4, 0, NULL, NULL, 0, 0), "
             "('C', 84, '202410', '11680', 'x', 2, 60000, 0, NULL, 2, 0, NULL, NULL, 0, 0);")
    # B: 최근 거래 2건뿐 → 기준 시세 없음
    _deal(db, "B", "2026-10-01", 50000); _deal(db, "B", "2026-10-05", 51000)
    # C: 최근 60·90일엔 없고 100~180일 전 3건 → 180일 창, 신뢰도 낮음. 전고점 20억, 저점 10억, 현재 14억 → 회복 40% 지연
    _deal(db, "C", "2021-09-01", 200000); _deal(db, "C", "2023-03-01", 100000)
    for d in ("2026-05-01", "2026-05-10", "2026-06-01"):
        _deal(db, "C", d, 140000)

    db.query(render(TODAY, 4000))
    m = {r["apt_seq"]: r for r in select(db, "SELECT * FROM complex_metrics")}
    a, b, c = m["A"], m["B"], m["C"]
    assert (a["ref_10k"], a["ref_n"], a["ref_days"], a["confidence"]) == (170000, 3, 60, "높음")
    assert (a["peak_10k"], a["peak_month"], a["trough_10k"], a["pattern"]) == (150000, "202106", 100000, "신고가 돌파")
    assert (a["jeonse_10k"], a["jeonse_n"], a["jeonse_src"], float(a["jeonse_ratio"])) == (80000, 2, "신규", 47.1)
    assert (float(a["band_lo"]), float(a["band_hi"])) == (42.0, 56.0)       # 17억: 50→30, 60→50 구간 40% 지점
    assert a["high_10k"] == 180000 and a["n_365"] == 4
    assert (a["ref_lo_10k"], a["ref_hi_10k"], a["ref_floor1_n"]) == (160000, 180000, 1)
    assert b["ref_10k"] is None and b["pattern"] is None and b["jeonse_ratio"] is None
    assert (c["ref_10k"], c["ref_days"], c["confidence"], c["pattern"], float(c["recovery"])) == (140000, 180, "낮음", "회복 지연", 0.4)
    assert c["no_rebound"] is False
    assert (a["jeonse_24m_10k"], a["jeonse_24m_n"], a["reverse_risk"], a["jeonse_24m_approx"]) == (85000, 3, None, False)   # 새 계약 2건뿐 → 역전세 판정 안 함
    assert (a["jeonse_months"], a["jeonse_excl"]) == (6, None)
    assert (c["jeonse_24m_10k"], c["jeonse_24m_n"], c["jeonse_24m_approx"]) == (60000, 2, True)
    # 전고점: 18억 거래 직전 최고가는 17억 (직거래 999,999 와 해제 990,000 은 제외)
    ph = {r["price_10k"]: r["prev_high_10k"] for r in select(db, "SELECT price_10k, prev_high_10k FROM deals WHERE apt_seq = 'A'")}
    assert ph[180000] == 170000 and ph[160000] == 150000 and ph[150000] in (None, 150000)


def test_metrics_with_deal_anchor():
    """저장 구조 C: 2년 전 거래는 DB 에 없고 deal_anchor 에 고정값만 있다."""
    if not URL:
        return
    db = _db()
    db.query("INSERT INTO deal_anchor VALUES ('D', 84, 200000, '2021-08-01', 190000, '202108', 120000, '202212', 90000);")
    _deal(db, "D", "2026-09-01", 150000); _deal(db, "D", "2026-09-10", 160000); _deal(db, "D", "2026-10-01", 170000)
    db.query(render(TODAY, 4000))
    d = select(db, "SELECT * FROM complex_metrics WHERE apt_seq = 'D'")[0]
    assert (d["ref_10k"], d["peak_10k"], d["peak_month"], d["trough_10k"], d["trough_month"]) == (160000, 190000, "202108", 120000, "202212")
    assert d["pattern"] == "회복 지연" and float(d["recovery"]) == 0.571
    assert d["high_10k"] == 200000 and str(d["high_date"]) == "2021-08-01" and d["base2020_10k"] == 90000
    prev = {r["price_10k"]: r["prev_high_10k"] for r in select(db, "SELECT price_10k, prev_high_10k FROM deals WHERE apt_seq = 'D'")}
    assert prev == {150000: 200000, 160000: 200000, 170000: 200000}   # 보관 구간 최고가가 전고점


def test_metrics_turnover_e3():
    """C2 회전율(세대수 대비 월 거래), E3 같은 시군구에서 ㎡당 10~40% 비싼 단지."""
    if not URL:
        return
    db = _db()
    db.query("INSERT INTO kapt_complexes (kapt_code, kapt_name, region_code, households, hh_lt60, hh_60_85, listed_at) VALUES "
             "('KA', 'a', '11680', 200, 0, 200, '2026-10-01'), ('KB', 'b', '11680', 1000, 940, 60, '2026-10-01');")
    db.query("INSERT INTO complexes (apt_seq, apt_name, region_code, umd_name, kapt_code, updated_at) VALUES "
             "('A', 'a', '11680', '역삼동', 'KA', '2026-10-01'), ('B', 'b', '11680', '역삼동', 'KB', '2026-10-01'), "
             "('C', 'c', '11680', '대치동', NULL, '2026-10-01');")
    # A: 2025-09~2026-08 에 12건(해제 1건 빼고) → 월 1건 / 200세대 = 0.5% → 꽤 괜찮음. 기준 시세 10억
    for mth in range(9, 21):
        y, mm = 2025 + (mth - 1) // 12, (mth - 1) % 12 + 1
        _deal(db, "A", f"{y}-{mm:02d}-10", 100000)
    _deal(db, "A", "2026-08-11", 100000, cancelled=True)
    for _ in range(5):                 # 같은 날 직거래 5건 = 일괄 매매(0081) → 회전율에서 뺀다
        _deal(db, "A", "2026-05-20", 90000, dtype="직거래")
    for d in ("2026-09-01", "2026-09-10", "2026-10-01"):
        _deal(db, "A", d, 100000)
        _deal(db, "B", d, 120000)      # B: ㎡당 20% 비쌈 → A 의 E3
        _deal(db, "C", d, 200000)      # C: 100% 비쌈 → 제외
    db.query(render(TODAY, 4000))
    m = {r["apt_seq"]: r for r in select(db, "SELECT * FROM complex_metrics")}
    a = m["A"]
    assert (a["households"], float(a["turnover_pct"]), a["turnover_state"]) == (200, 0.5, "꽤 괜찮음")
    assert m["B"]["turnover_state"] == "적음" and m["C"]["turnover_pct"] is None
    assert (a["e3_seqs"], a["e3_target_10k"]) == ("B", 120000)
    assert m["B"]["e3_seqs"] is None          # C 는 B 보다 67% 비싸 범위 밖
    # V3: 같은 구 84㎡ 구간 중앙값 0.25%. A 구간 200세대 0.5% → 이유 없음. B 구간 60세대, 12개월 거래 0 (절반 미만) → '세대수 적음'
    assert (a["c6_band_hh"], float(a["c6_band_turn"]), float(a["c6_region_med"]), a["c6_reason"]) == (200, 0.5, 0.25, None)
    assert (m["B"]["c6_band_hh"], float(m["B"]["c6_band_turn"]), m["B"]["c6_reason"]) == (60, 0.0, "세대수 적음")


def test_metrics_e3_lifezone():
    """E3: 같은 생활권 먼저, 아니면 5km 안·한강 같은 쪽 가까운 순. 한강 건너는 가까워도 뺀다."""
    if not URL:
        return
    db = _db()
    db.query("INSERT INTO adm_dong (adm_cd, adm_nm, year, han_side) VALUES ('S1', 's', 2025, '남'), ('N1', 'n', 2025, '북');")
    rows = [("A", 37.5000, 127.0000, "Z1", "S1"), ("F", 37.5000, 127.0700, "Z1", "S1"),   # F: 약 6.2km 지만 같은 생활권
            ("P1", 37.5050, 127.0000, "Z2", "S1"), ("P2", 37.5100, 127.0000, "Z2", "S1"),   # 0.6km·1.1km, 다른 생활권
            ("R", 37.5020, 127.0000, "Z3", "N1"),                                              # 0.2km 지만 한강 건너
            ("P3", 37.5000, 127.0300, "Z2", "S1")]                                             # 2.6km
    db.query("INSERT INTO complexes (apt_seq, apt_name, region_code, umd_name, updated_at, lat, lng, lifezone_id, adm_cd) VALUES " + ", ".join(
        f"({lit(s)}, 'x', '11680', '역삼동', '2026-10-01', {la}, {lo}, {lit(z)}, {lit(ad)})" for s, la, lo, z, ad in rows) + ";")
    for d in ("2026-09-01", "2026-09-10", "2026-10-01"):
        _deal(db, "A", d, 100000)
        for s in ("F", "P1", "P2", "R", "P3"):
            _deal(db, s, d, 120000)
    db.query(render(TODAY, 4000))
    a = {r["apt_seq"]: r for r in select(db, "SELECT * FROM complex_metrics")}["A"]
    assert a["e3_seqs"] == "F,P1,P2"          # 같은 생활권 F 먼저, 그다음 가까운 P1·P2 (R 은 한강 건너, P3 는 4번째)


def test_metrics_e2():
    """E2: 같은 생활권 다른 단지 ㎡당 기준 시세 중앙값 대비. 3곳 안 되면 1.5km 안(한강 같은 쪽)."""
    if not URL:
        return
    db = _db()
    db.query("INSERT INTO adm_dong (adm_cd, adm_nm, year, han_side) VALUES ('S1', 's', 2025, '남'), ('N1', 'n', 2025, '북');")
    rows = [("A", 37.5000, 127.0000, "Z1", "S1", 100000), ("B", 37.5000, 127.0300, "Z1", "S1", 120000),
            ("C", 37.5000, 127.0350, "Z1", "S1", 140000), ("D", 37.5000, 127.0400, "Z1", "S1", 130000),
            ("X", 37.6000, 127.0000, "Z9", "S1", 100000), ("Y", 37.6050, 127.0000, "Z8", "S1", 150000),
            ("W", 37.6080, 127.0000, "Z7", "S1", 150000), ("V", 37.6100, 127.0000, "Z6", "S1", 150000),
            ("R", 37.6020, 127.0000, "Z5", "N1", 300000)]
    db.query("INSERT INTO complexes (apt_seq, apt_name, region_code, umd_name, updated_at, lat, lng, lifezone_id, adm_cd) VALUES " + ", ".join(
        f"({lit(s)}, 'x', '11680', '역삼동', '2026-10-01', {la}, {lo}, {lit(z)}, {lit(ad)})" for s, la, lo, z, ad, _ in rows) + ";")
    for d in ("2026-09-01", "2026-09-10", "2026-10-01"):
        for s, *_, p in rows:
            _deal(db, s, d, p)
    db.query(render(TODAY, 4000))
    m = {r["apt_seq"]: r for r in select(db, "SELECT * FROM complex_metrics")}
    assert (float(m["A"]["e2_ratio"]), m["A"]["e2_n"], m["A"]["e2_basis"]) == (0.769, 3, "생활권")     # 10억 ÷ 13억
    assert (float(m["X"]["e2_ratio"]), m["X"]["e2_n"], m["X"]["e2_basis"]) == (0.667, 3, "반경 1.5km")  # R 은 한강 건너


def test_metrics_e4():
    """E4 ① 84㎡ 천장 = E3 비교 단지 59㎡ 기준 시세, ② 단지 안 평형 압축 (작가 예 24평 11억 / 32평 13억 / 42평 14억)."""
    if not URL:
        return
    db = _db()
    db.query("INSERT INTO complexes (apt_seq, apt_name, region_code, umd_name, updated_at) VALUES "
             "('A', 'a', '11680', '역삼동', '2026-10-01'), ('B', 'b', '11680', '역삼동', '2026-10-01');")
    for d in ("2026-09-01", "2026-09-10", "2026-10-01"):
        _deal(db, "A", d, 110000, area=59.9)
        _deal(db, "A", d, 130000, area=84.9)
        _deal(db, "A", d, 140000, area=114.9)
        _deal(db, "B", d, 156000, area=84.9)        # ㎡당 20% 비쌈 → A 84 의 E3
        _deal(db, "B", d, 125000, area=59.9)        # B 59㎡ 12.5억 = A 84㎡ 천장
    db.query(render(TODAY, 4000))
    m = {(r["apt_seq"], r["area_group"]): r for r in select(db, "SELECT * FROM complex_metrics")}
    a = m[("A", 84)]
    assert a["e3_seqs"] == "B" and (a["e4_cap_10k"], a["e4_cap_n"]) == (125000, 1)
    assert m[("A", 59)]["e4_cap_10k"] is None                     # 84㎡ 행만
    assert float(a["e4_compress"]) == 0.417 and float(m[("A", 114)]["e4_compress"]) == 0.417   # (1억/30㎡) ÷ (2억/25㎡)
    assert a["e4_sizes"] == "59㎡ 11.0억 / 84㎡ 13.0억 / 114㎡ 14.0억"
    assert m[("B", 84)]["e4_compress"] is None                    # 대형 거래 없음


def test_metrics_e5_e7():
    """E5 생활권 대형/중형 ㎡당 비율(단지 3곳+), E7 신축·준신축·구축 ㎡당 중앙가(구간 단지 2곳+)."""
    if not URL:
        return
    db = _db()
    db.query("INSERT INTO lifezone (zone_id, name, units, n_complex, built) VALUES ('Z1', 'z', 'S:a', 5, '2026-10-01');")
    cx = [("N1", 2023, 120000), ("N2", 2022, 100000), ("M1", 2015, 90000), ("M2", 2012, 80000), ("O1", 2000, 60000)]
    db.query("INSERT INTO complexes (apt_seq, apt_name, region_code, umd_name, updated_at, build_year, lifezone_id) VALUES " + ", ".join(
        f"({lit(s)}, 'x', '11680', '역삼동', '2026-10-01', {y}, 'Z1')" for s, y, _ in cx) + ";")
    for d in ("2026-09-01", "2026-10-01"):
        for i, (s, _, p) in enumerate(cx):
            _deal(db, s, d, p, area=84.0)
            if i < 3:
                _deal(db, s, d, round(p * 120 / 84 * (0.8 + 0.05 * i)), area=120.0)   # ㎡당 비율 0.80 / 0.85 / 0.90
    db.query(render(TODAY, 4000))
    z = select(db, "SELECT * FROM lifezone")[0]
    assert (float(z["e5_ratio"]), z["e5_n"]) == (0.85, 3)
    # 신축 N1·N2: 84㎡ 와 120㎡ 섞인 단지 중앙가 → 두 단지 중앙값. 구축은 1곳이라 없음
    assert z["e7_n"] == "2/2/1" and z["e7_old_ppm"] is None
    assert float(z["e7_mid_ppm"]) == round((90000 * (1 + 0.9) / 2 / 84 + 80000 / 84) / 2, 1)
    assert z["e7_new_ppm"] is not None


def test_metrics_f1():
    """F1: 같은 생활권·시군구 24개월 입주 공급 세대, 입주장(최근 6개월 입주), 가장 큰 다음 입주."""
    if not URL:
        return
    db = _db()
    db.query("INSERT INTO complexes (apt_seq, apt_name, region_code, umd_name, updated_at, lifezone_id) VALUES "
             "('A', 'a', '11680', '역삼동', '2026-10-01', 'Z1'), ('B', 'b', '11680', '역삼동', '2026-10-01', 'Z2');")
    for d in ("2026-09-01", "2026-10-01"):
        _deal(db, "A", d, 100000)
        _deal(db, "B", d, 100000)
    rows = [("p1", "입주중", 500, "202606", "Z1"), ("p2", "다음", 800, "202703", "Z1"), ("p3", "작은", 100, "202612", "Z1"),
            ("p4", "멀리", 900, "202901", "Z1"), ("p5", "옛날", 700, "202601", "Z1"), ("p6", "옆생활권", 300, "202701", "Z2")]
    db.query("INSERT INTO presale (house_no, name, address, households, move_in_ym, region_code, lifezone_id, updated) VALUES " + ", ".join(
        f"({lit(h)}, {lit(n)}, 'x', {hh}, {lit(ym)}, '11680', {lit(z)}, '2026-10-12')" for h, n, hh, ym, z in rows) + ";")
    db.query("UPDATE presale SET total_hh = 1600 WHERE house_no = 'p2';")   # 정비사업 총 세대 보정이 있으면 그 값을 쓴다
    db.query(render(TODAY, 4000))
    a = select(db, "SELECT * FROM complex_metrics WHERE apt_seq = 'A'")[0]
    assert (a["f1_zone_24m"], a["f1_sgg_24m"]) == (1700, 2000)          # 2026-10 ~ 2028-09: 다음 800 + 작은 100 (+ 옆생활권 300 은 시군구만)
    assert a["f1_ipju"] == "입주중(2026.06, 500세대)"                  # 2026-05 ~ 2026-10 입주
    assert a["f1_next"] == "다음(2027.03, 1600세대)"


def test_metrics_f1_plan():
    """한국부동산원 입주 예정 물량이 다루는 달(2026-07~2027-06)은 그 표만, 범위 밖 달은 청약홈."""
    if not URL:
        return
    db = _db()
    db.query("INSERT INTO complexes (apt_seq, apt_name, region_code, umd_name, updated_at, lifezone_id) VALUES ('A', 'a', '11680', '역삼동', '2026-10-01', 'Z1');")
    for d in ("2026-09-01", "2026-10-01"):
        _deal(db, "A", d, 100000)
    db.query("INSERT INTO presale (house_no, name, address, households, move_in_ym, region_code, lifezone_id, updated, total_hh) VALUES "
             "('p1', '청약홈안', 'x', 100, '202703', '11680', 'Z1', '2026-10-12', 230), "      # 부동산원 범위 안 → 무시
             "('p2', '청약홈밖', 'x', 300, '202801', '11680', 'Z1', '2026-10-12', NULL);")    # 범위 밖 → 사용
    db.query("INSERT INTO ipju_plan (name, address, area, kind, households, move_in_ym, region_code, lifezone_id, file_name, loaded) VALUES "
             "('부동산원', 'x', '서울', '분양임대', 3064, '202703', '11680', 'Z1', 'f', '2026-10-12'), "
             "('지난입주', 'x', '서울', '분양', 500, '202607', '11680', 'Z1', 'f', '2026-10-12'), "
             "('끝', 'x', '서울', '임대', 10, '202706', '11680', 'Z2', 'f', '2026-10-12');")
    db.query(render(TODAY, 4000))
    a = select(db, "SELECT * FROM complex_metrics WHERE apt_seq = 'A'")[0]
    assert (a["f1_zone_24m"], a["f1_sgg_24m"]) == (3364, 3374)
    assert a["f1_ipju"] == "지난입주(2026.07, 500세대)" and a["f1_next"] == "부동산원(2027.03, 3064세대)"


def test_metrics_prev_high_after_cancel():
    """오래된 거래가 나중에 해제되면, 전고점 재계산 기간(PREV_DAYS) 밖 거래도 그 단지·면적군은 다시 계산한다."""
    if not URL:
        return
    db = _db()
    db.query("INSERT INTO complexes (apt_seq, apt_name, region_code, umd_name, updated_at) VALUES ('A', 'a', '11680', '역삼동', '2026-10-01');")
    _deal(db, "A", "2026-01-10", 150000)            # 나중에 해제될 고가
    _deal(db, "A", "2026-03-10", 120000)
    _deal(db, "A", "2026-05-10", 125000)            # PREV_DAYS(30) 밖
    db.query(render(TODAY, 4000))
    pick = lambda: {r["contract_date"].isoformat() if hasattr(r["contract_date"], "isoformat") else r["contract_date"]: r["prev_high_10k"]
                    for r in select(db, "SELECT contract_date::text AS contract_date, prev_high_10k FROM deals")}
    assert pick()["2026-05-10"] == 150000
    key = select(db, "SELECT deal_key FROM deals WHERE price_10k = 150000")[0]["deal_key"]
    db.query(f"UPDATE deals SET is_cancelled = true WHERE deal_key = {lit(key)}; "
             f"INSERT INTO deal_events (deal_key, event, event_date) VALUES ({lit(key)}, 'cancelled', {lit(TODAY)});")
    db.query(render(TODAY, 30))
    assert pick()["2026-05-10"] == 120000             # 해제된 15억이 빠지고 3월 12억


def test_metrics_d4_a5():
    if not URL:
        return
    db = _db()
    # P: 84㎡ 기준 시세 15억(최근 60일 3건), 59㎡ 는 최근 180일 거래 1건뿐 → 기준 시세 없음 → A5 로 추정
    for d in ("2026-09-01", "2026-09-10", "2026-10-01"):
        _deal(db, "P", d, 150000)
    for d in ("2025-03-01", "2025-04-01"):                       # 2년 안 59㎡ 2건: ㎡당 100,000/59.9
        _deal(db, "P", d, 100000, area=59.9)
    _deal(db, "P", "2026-01-05", 105000, area=59.9)
    for d in ("2025-03-02", "2025-04-02"):                       # 같은 시기 84㎡: ㎡당 140,000/84.9
        _deal(db, "P", d, 140000)
    # 전세: 2026-06~08 평균 50,000(4건) vs 2025-06~08 60,000(4건) → -16.7% 하락, 매매는 판정 없음, 입주 없음 → '둘 다 아님'
    for ym, v in (("202506", 60000), ("202507", 60000), ("202606", 50000), ("202607", 50000)):
        db.query(f"INSERT INTO rent_monthly VALUES ('P', 84, '{ym}', '11680', 'x', 2, {v}, 0, NULL, 2, 0, NULL, NULL, 0, 0);")
    db.query(render(TODAY, 120))
    r = {(x["area_group"]): x for x in select(db, "SELECT area_group, ref_10k, a5_est_10k, a5_from_ag, a5_n, d4_jeonse_chg, d4_n, d4_cause "
                                                  "FROM complex_metrics WHERE apt_seq = 'P'")}
    assert r[84]["ref_10k"] == 150000 and r[84]["a5_est_10k"] is None
    # 2026-11-25: 같은 분기끼리 비율. 겹치는 분기 = 2025 1·2분기(최근 4개 분기엔 없음) → 2년 같은 분기 비율 (10억/59.9) ÷ (14억/84.9)
    m59, m84 = 100000 / 59.9, 140000 / 84.9
    assert r[59]["a5_from_ag"] == 84 and r[59]["a5_n"] >= 2
    assert abs(r[59]["a5_est_10k"] - round(150000 / 84 * (m59 / m84) * 59)) <= 1
    assert float(r[84]["d4_jeonse_chg"]) == round((50000 / 60000 - 1) * 100, 2) and r[84]["d4_n"] == "4 / 4"
    assert r[84]["d4_cause"] == "둘 다 아님"
    # 지역(R-ONE 강남구) 국면이 하락장이면 '매매 하락' — 단지 실거래 국면이 아니라 지역 국면을 본다(0064)
    db.query("INSERT INTO complexes (apt_seq, apt_name, region_code, umd_name, updated_at) VALUES ('P', 'x', '11680', '대치동', now());")
    db.query("INSERT INTO rone_regions VALUES (50009, '서울>강남지역>동남권>강남구', '강남구', '11680');")
    db.query("INSERT INTO region_phase (stat, cls_id, asof, chg_12m, phase) VALUES ('sale', 50009, '2026-10-05', -4.1, '하락장');")
    db.query(render(TODAY, 120))
    assert select(db, "SELECT d4_cause FROM complex_metrics WHERE apt_seq = 'P' AND area_group = 84")[0]["d4_cause"] == "매매 하락"
    assert select(db, "SELECT region_name, phase, sido_level FROM complex_region_phase")[0] == {"region_name": "강남구", "phase": "하락장", "sido_level": False}


def test_metrics_prev_high_not_rewritten():
    """2026-11-21: 전고점이 그대로면 매일 다시 써서 빈 자리(죽은 행)를 만들지 않는다(DB 340 → 370MB)."""
    if not URL:
        return
    db = _db()
    db.query("INSERT INTO complexes (apt_seq, apt_name, region_code, umd_name, updated_at) VALUES ('A', 'a', '11680', '역삼동', '2026-10-01');")
    _deal(db, "A", "2026-09-10", 120000)
    _deal(db, "A", "2026-10-01", 125000)
    db.query(render(TODAY, 90))
    xmin = lambda: {r["deal_key"]: r["x"] for r in select(db, "SELECT deal_key, xmin::text AS x FROM deals")}
    a = xmin()
    db.query(render(TODAY, 90))
    assert xmin() == a
    _deal(db, "A", "2026-09-20", 130000)                 # 사이에 더 비싼 거래가 늦게 들어오면 그 뒤 거래만 고쳐 쓴다
    db.query(render(TODAY, 90))
    b = xmin()
    assert [k for k in a if a[k] != b[k]] == [k for k in a if select(db, f"SELECT contract_date::text d FROM deals WHERE deal_key = {lit(k)}")[0]["d"] == "2026-10-01"]


def test_metrics_a5_same_quarter():
    """2026-11-25 송파더센트레: 84㎡ 2년 거래가 쌀 때 몰려 있으면 2년 중앙가 비율이 59㎡ 를 부풀린다 → 최근 4개 분기 같은 분기끼리 비율."""
    if not URL:
        return
    db = _db()
    for d in ("2025-01-10", "2025-01-20", "2025-02-10", "2025-02-20", "2025-03-10"):   # 84㎡ 옛 거래 5건(㎡당 싸게), 이때 59㎡ 거래 없음
        _deal(db, "Q", d, 100000)
    for d, p84, p59 in (("2026-02-10", 140000, 98700), ("2026-05-10", 145000, 102200)):   # 같은 분기: ㎡당 거의 같음
        _deal(db, "Q", d, p84)
        _deal(db, "Q", d, p59, area=59.9)
    for d in ("2026-09-01", "2026-09-10", "2026-10-01"):   # 84㎡ 기준 시세 15억
        _deal(db, "Q", d, 150000)
    db.query(render(TODAY, 120))
    r = select(db, "SELECT a5_est_10k FROM complex_metrics WHERE apt_seq = 'Q' AND area_group = 59")[0]["a5_est_10k"]
    qs = sorted([(98700 / 59.9) / (140000 / 84.9), (102200 / 59.9) / (145000 / 84.9)])
    assert abs(r - round(150000 / 84 * (sum(qs) / 2) * 59)) <= 1          # 같은 분기 비율 중앙값(2개 평균)
    old = (100450 / 59.9) / (120000 / 84.9)                                 # 2년 중앙가 비율이었다면(59㎡ 10.045억, 84㎡ 10건 중앙 12억) 약 1.19배
    assert r < round(150000 / 84 * old * 59) * 0.9


def test_metrics_c12_3y():
    """C12 3년 비교: 최근 6개월(TODAY 2026-10 → 2026-04~09) 중앙값 ÷ deal_y3(2023-04~09) − 1, 두 기간 3건 이상.
    생활권 = 같은 생활권·같은 면적군 5곳 이상이면 그 중앙값."""
    if not URL:
        return
    db = _db()
    seqs = ["A", "B", "C", "D", "E", "F"]
    db.query("INSERT INTO complexes (apt_seq, apt_name, region_code, umd_name, updated_at, lifezone_id) VALUES " + ", ".join(
        f"({lit(s)}, 'x', '11680', '역삼동', '2026-10-01', 'Z1')" for s in seqs) + ";")
    for i, s in enumerate(seqs):
        for d in ("2026-05-10", "2026-06-10", "2026-07-10"):
            _deal(db, s, d, 120000 + i * 6000)        # 지금 12억, 12.6억, …
        _deal(db, s, "2026-10-05", 999999)            # 이번 달(10월)은 창 밖
        _deal(db, s, "2026-06-11", 1, floor=1)        # 1층은 뺀다
    db.query("INSERT INTO deal_y3 (apt_seq, area_group, from_month, to_month, n, median_10k) VALUES "
             + ", ".join(f"({lit(s)}, 84, '202304', '202309', {2 if s == 'F' else 4}, 80000)" for s in seqs)
             + ", ('A', 59, '202212', '202305', 5, 1);")   # 창이 다른 행은 안 쓴다
    db.query(render(TODAY, 120))
    m = {r["apt_seq"]: r for r in select(db, "SELECT * FROM complex_metrics WHERE area_group = 84")}
    assert (m["A"]["m6_10k"], m["A"]["m6_n"], m["A"]["y3_10k"]) == (120000, 3, 80000)
    assert float(m["A"]["chg_36m"]) == 50.0 and float(m["E"]["chg_36m"]) == 80.0
    assert m["F"]["chg_36m"] is None                   # 3년 전 2건 → 없음
    assert float(m["A"]["region_chg_36m"]) == 65.0     # A~E 50·57.5·65·72.5·80 의 중앙값


def _rent(db, seq, dep, typ="신규", ym="202610", n=[0]):
    n[0] += 1
    db.query("INSERT INTO rents (rent_key, apt_seq, apt_name, region_code, contract_month, contract_date, area_m2, deposit_10k, monthly_rent_10k, "
             "contract_type, used_renewal_right, last_seen_date, disappeared) "
             f"VALUES ('j{n[0]}', {lit(seq)}, 'x', '11680', '{ym}', '{ym[:4]}-{ym[4:]}-05', 59.9, {dep}, 0, '{typ}', FALSE, '2026-10-10', FALSE);")


def _rm(db, seq, ym, n, med):
    db.query(f"INSERT INTO rent_monthly VALUES ({lit(seq)}, 59, '{ym}', '11680', 'x', {n}, {med}, {n}, {med}, 0, 0, NULL, NULL, 0, 0);")


def test_jeonse_window():
    """새 전세 계약 3건 미만이면 6개월로, 공공임대 추정은 빼고, 그래도 3건이 안 되면 역전세를 판정하지 않는다."""
    if not URL:
        return
    db = _db()
    for s in "EFGHI":
        for d in ("2026-09-01", "2026-09-10", "2026-10-01"):
            _deal(db, s, d, 160000, area=59.9)
        db.query(f"INSERT INTO rent_j24 VALUES ('{s}', 59, '202409', '202411', 5, 50250);")
    # E: 1건(5.0억) + 앞 4달 5.15억·7.0억 → 6개월 3건 중앙값 5.15억, 위험 아님. 5월(6개월 밖)은 안 씀
    _rent(db, "E", 50000); _rm(db, "E", "202609", 1, 1)      # 202609 = 전월이라 rents 로만 센다
    _rm(db, "E", "202608", 1, 51500); _rm(db, "E", "202606", 1, 70000); _rm(db, "E", "202604", 9, 30000)
    # F: 공공임대 3건(끝수 있는 같은 금액) + 민간 3건 → 3건만, 2달치
    for v in (44628, 44628, 44628, 88000, 89000, 90000):
        _rent(db, "F", v)
    # G: 새 계약 2건뿐 → 판정 없음. 앞달 공공임대로 보이는 달(3건, 끝수)은 통째로 뺌
    _rent(db, "G", 40000); _rent(db, "G", 41000, ym="202609"); _rm(db, "G", "202607", 4, 33333)
    # H: 갱신만 → '전체', 판정 없음
    for v in (40000, 41000, 42000):
        _rent(db, "H", v, "갱신")
    # I: 이번 두 달엔 없고 앞 4달에만 3건, 2년 전보다 낮음 → 위험
    _rm(db, "I", "202607", 3, 45000)
    db.query(render(TODAY, 4000))
    m = {r["apt_seq"]: r for r in select(db, "SELECT * FROM complex_metrics")}
    get = lambda s: tuple(m[s][k] for k in ("jeonse_10k", "jeonse_n", "jeonse_src", "jeonse_months", "jeonse_excl", "reverse_risk"))
    assert get("E") == (51500, 3, "신규", 6, None, False)
    assert get("F") == (89000, 3, "신규", 2, 3, False)
    assert get("G") == (40500, 2, "신규", 6, 4, None)
    assert get("H") == (41000, 3, "전체", None, None, None)
    assert get("I") == (45000, 3, "신규", 6, None, True)
