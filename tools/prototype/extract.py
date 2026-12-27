"""시안용 원자료를 DB 에서 뽑는다 → tools/prototype/out/raw.json. 실행: python tools/prototype/extract.py"""
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'tools/prototype/out'; OUT.mkdir(exist_ok=True)
from collector.db import connect, lit, select
from collector.access import door_min
from collector.infra import dist_m, nearest
from collector.regions import REGIONS
from collector.volume import not_bulk
db = connect(keep=True)   # HC_DB_BACKEND(기본 api). Actions(site.yml)는 psql — 하나를 열어 두고 계속(2026-12-05, 질문 88번 × 새 접속)
out = {}
# A. 서울 월별 거래량(해제·일괄 매매 제외, 2026-11-02)과 84㎡ 중위 가격
#    DB 에 없는 옛 달(저장 구조 C: 2년 이전은 보관 파일)은 deal_region_month 의 서울 합계('11')로 채운다
out['monthly'] = select(db, f"""
 SELECT contract_month m, n_all - n_cancelled n, p84_median_10k p84 FROM deal_region_month
 WHERE region_code = '11' AND contract_month < (SELECT min(contract_month) FROM deals)
 UNION ALL
 SELECT contract_month m, count(*) FILTER (WHERE NOT is_cancelled AND {not_bulk()}) n,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY price_10k) FILTER (WHERE NOT is_cancelled AND deal_type='중개' AND area_group IN (84,85)) p84
 FROM deals WHERE region_code LIKE '11%' GROUP BY 1 ORDER BY 1""")
# A2. C1 신고 지연 보정 (volume_nowcast, jobs/volume.py) — 서울 최신
out['nowcast'] = select(db, """SELECT contract_month m, observed, share, est, lo, hi, est_full FROM volume_nowcast
 WHERE region_code = '11' AND asof = (SELECT max(asof) FROM volume_nowcast)""")
# B. 오늘 처음 등록된 거래 + 전고점 (직거래·해제 제외, 4.3)
#    전고점은 서버가 계산한 deals.prev_high_10k (DB 거래 + 보관 구간 최고가, sql/metrics.sql 1) 를 그대로 쓴다
PREV = "d.prev_high_10k"
out['today'] = select(db, f"""
 SELECT d.apt_name, d.apt_seq, d.region_code, d.contract_date::text cd, d.area_m2, d.area_group, d.floor, d.price_10k,
  d.deal_type, d.is_cancelled, {PREV} prev_high,
  (SELECT count(*) FROM deals p WHERE p.apt_seq=d.apt_seq AND p.area_group=d.area_group) hist_n
 FROM deals d WHERE d.first_seen_date = '2026-10-12' ORDER BY d.price_10k DESC""")
# C. 서울 최근 2개월 신고가
out['recent_highs'] = select(db, f"""
 SELECT * FROM (SELECT d.apt_name, d.region_code, d.contract_date::text cd, d.area_group, d.floor, d.price_10k, {PREV} prev_high
  FROM deals d WHERE d.region_code LIKE '11%' AND d.contract_month IN ('202609','202610')
  AND NOT d.is_cancelled AND d.deal_type='중개') t WHERE prev_high IS NOT NULL ORDER BY cd""")
# D. 비교 단지
SEQS = ['11710-8865','11680-218','11740-4628','11200-3120','11590-3954','11410-4479','11230-2587','11500-5419','11350-133']
sl = ",".join(f"'{s}'" for s in SEQS)
out['cx_deals'] = select(db, f"""SELECT apt_seq, apt_name, contract_date::text cd, area_group, floor, price_10k, deal_type, is_cancelled
 FROM deals WHERE apt_seq IN ({sl}) AND area_group IN (84,85) ORDER BY contract_date""")
# 저장 구조 C: DB 에 없는 옛 거래는 시군구별 과거 파일(deals_hist_<시군구>.csv.gz)에서. HC_ARCHIVE(기본 dir:data/archive)
import math
from collector.archive import decode, open_store
import os
_store = open_store(os.environ.get('HC_ARCHIVE') or f'dir:{ROOT}/data/archive')
_first = min((r['cd'] for r in out['cx_deals']), default='9999')
for _rc in sorted({s.split('-')[0] for s in SEQS}):
    _data = _store.get(f'deals_hist_{_rc}.csv.gz')
    if _data is None:
        print(f'  과거 파일 없음: deals_hist_{_rc}.csv.gz (단지 차트는 DB 구간만)')
        continue
    for r in decode(_data):
        ag = math.floor(float(r['area_m2']))
        if r['apt_seq'] in SEQS and ag in (84, 85) and r['contract_date'] < _first:
            out['cx_deals'].append(dict(apt_seq=r['apt_seq'], apt_name=r['apt_name'], cd=r['contract_date'], area_group=ag, floor=int(r['floor']),
                                        price_10k=int(r['price_10k']), deal_type=r['deal_type'], is_cancelled=r['is_cancelled'] in ('1', 'True', 'true')))
out['cx_deals'].sort(key=lambda r: r['cd'])
out['cx_rent'] = select(db, f"""SELECT apt_seq, contract_month m, area_group, n_jeonse, jeonse_median_10k, n_jeonse_new, jeonse_new_median_10k, n_jeonse_renew
 FROM rent_monthly WHERE apt_seq IN ({sl}) AND area_group IN (84,85) ORDER BY contract_month""")
# DB 에는 최근 17개월만(0053). 그 전은 시군구별 rentsum 파일
from jobs.rent_archive import iter_sums
_rfirst = min((r['m'] for r in out['cx_rent']), default='999999')
for r in iter_sums(_store, sorted({s.split('-')[0] for s in SEQS})):
    if r['apt_seq'] in SEQS and int(r['area_group']) in (84, 85) and r['contract_month'] < _rfirst:
        out['cx_rent'].append(dict(apt_seq=r['apt_seq'], m=r['contract_month'], area_group=int(r['area_group']),
                                   **{k: (int(r[k]) if r[k] != '' else None) for k in ('n_jeonse', 'jeonse_median_10k', 'n_jeonse_new', 'jeonse_new_median_10k', 'n_jeonse_renew')}))
out['cx_rent'].sort(key=lambda r: r['m'])
out['cx_phase'] = select(db, f"""SELECT apt_seq, area_group, phase, pattern, chg_12m, up_months, down_months, last3, region_chg_12m, rel_strength,
 jeonse_10k, jeonse_n, jeonse_src, jeonse_24m_10k, jeonse_24m_n, jeonse_24m_approx, reverse_risk, jeonse_months, jeonse_excl, reserve_10k, real_ref_10k, base2020_10k, real_chg_2020,
 households, turnover_pct, turnover_state, e3_seqs, e3_target_10k, e3_chg_12m, rel_strength_e3, e2_ratio, e2_n, e2_basis, e4_cap_10k, e4_cap_n, e4_compress, e4_sizes,
 f1_zone_24m, f1_sgg_24m, f1_ipju, f1_next, d4_jeonse_chg, d4_n, d4_cause, a5_est_10k, a5_from_ag, a5_n, c6_band_hh, c6_band_turn, c6_region_med, c6_reason
 FROM complex_metrics WHERE apt_seq IN ({sl}) AND area_group IN (84,85)""")
out['e3_names'] = select(db, f"""SELECT apt_seq, apt_name FROM complexes WHERE apt_seq IN (
 SELECT unnest(string_to_array(e3_seqs, ',')) FROM complex_metrics WHERE apt_seq IN ({sl}) AND area_group IN (84,85))""")
out['cx_access'] = select(db, f"""SELECT apt_seq, station_name, station_m, h2_cbd_min, h2_cbd_tr, h2_ybd_min, h2_ybd_tr, h2_gbd_min, h2_gbd_tr
 FROM complexes WHERE apt_seq IN ({sl})""")
# E8 상급지까지 거리 (complex_e8, jobs/locality.py) + H3 학원가 규모의 수도권 동 순위 (complexes.academy_exam, 법정동 단위)
out['cx_loc'] = select(db, f"""WITH a AS (SELECT region_code, umd_name, max(academy_exam) ac FROM complexes WHERE academy_exam IS NOT NULL GROUP BY 1, 2),
 r AS (SELECT region_code, umd_name, ac, rank() OVER (ORDER BY ac DESC) rk, count(*) OVER () n FROM a)
SELECT c.apt_seq, c.umd_name, r.ac, r.rk, r.n, d.grade, d.up_dong, d.up_grade, d.up_m, d.top_dong, d.top_m
 FROM complexes c LEFT JOIN r ON r.region_code = c.region_code AND r.umd_name = c.umd_name LEFT JOIN complex_e8 d ON d.apt_seq = c.apt_seq
 WHERE c.apt_seq IN ({sl})""")
# H5 정비사업: 서울·경기 재건축 구역 단계(redev_zone·complex_redev, jobs/redev.py) + 건축물대장(complex_bldg, jobs/bldg.py)
out['cx_redev'] = select(db, f"""SELECT r.apt_seq, z.zone_nm, z.biz_type, z.stage, z.stage_no, z.existing_hh, z.built_hh, z.zone_ymd::text, z.committee_ymd::text,
  z.assoc_ymd::text, z.impl_ymd::text, z.mgmt_ymd::text, z.construction_ymd::text, z.public_private, z.sale_hh, z.gen_sale_est, z.gen_ratio, z.gen_pct,
  z.src, z.district, z.gen_hh, z.member_hh, z.vl_old, z.vl_new
 FROM complex_redev r JOIN redev_zone z USING (code) WHERE r.apt_seq IN ({sl})""")
out['cx_bldg'] = select(db, f"SELECT apt_seq, land_area, land_src, use_zone, price_per_m2, vl_cap, hh, suspect, vl_rat, land_per_hh FROM complex_rebuild WHERE apt_seq IN ({sl})")
# R9 인지도(검색량, complex_search, jobs/searchtrend.py): 지수와 받은 단지 중 백분위
out['cx_search'] = select(db, f"""SELECT apt_seq, keyword, n_months, idx, round((100 * percent_rank() OVER (ORDER BY idx))::numeric, 1) AS pct, fetched_at::text
 FROM complex_search WHERE idx IS NOT NULL""")
out['cx_search'] = [r for r in out['cx_search'] if r['apt_seq'] in SEQS]
# B2 회복 패턴 검증 결과 (b2_validation, jobs/b2_check.py): 백테스트 + 분기 스냅숏 자동 평가
out['b2_validation'] = select(db, "SELECT asof::text, horizon_m, pattern, n, mean_excess, beat_pct, source FROM b2_validation ORDER BY asof, horizon_m, pattern")
# H6 주민 소득 (region_income, jobs/macro.py): 수도권 시군구 1인당 근로소득, 5년 전과 최신
out['income'] = select(db, """SELECT year, sido, name, region_codes, avg_pay_10k FROM region_income
 WHERE year IN ((SELECT max(year) FROM region_income), (SELECT (max(year)::int - 5)::text FROM region_income)) ORDER BY year, avg_pay_10k DESC""")
# C3·C4 하락기 환금성 (complex_liquidity, jobs/liquidity.py)
out['cx_liq'] = select(db, f"""SELECT apt_seq, households, peak_m, trough_m, drop_pct, window_src, down_n, down_turnover, down_rank, up_n, up_turnover, keep_ratio, keep_rank,
  (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY keep_ratio) FROM complex_liquidity x WHERE x.region_code = l.region_code) AS keep_region_med,
  (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY down_turnover) FROM complex_liquidity x WHERE x.region_code = l.region_code) AS down_region_med
 FROM complex_liquidity l WHERE apt_seq IN ({sl})""")
out['cx_zone'] = select(db, f"""SELECT c.apt_seq, z.name, z.e5_ratio, z.e5_n, z.e7_new_ppm, z.e7_mid_ppm, z.e7_old_ppm, z.e7_n, z.f1_react_rel, z.f1_react_n
 FROM complexes c JOIN lifezone z ON z.zone_id = c.lifezone_id WHERE c.apt_seq IN ({sl})""")
# D2. 급지 E1 (dong_grade 최신): 예시 단지의 동 급지·표시 3개
G = "(SELECT * FROM dong_grade WHERE asof = (SELECT max(asof) FROM dong_grade))"
out['cx_grade'] = select(db, f"""SELECT c.apt_seq, c.umd_name, g.grade, g.value_10k, g.q1_10k, g.q3_10k, g.n_complex, g.old_share,
  g.flag_rebuild, g.flag_gap, g.new_big_name, g.new_big_10k, g.asof::text asof, k.households
 FROM complexes c LEFT JOIN {G} g ON g.region_code = c.region_code AND g.umd_name = c.umd_name
 LEFT JOIN kapt_complexes k ON k.kapt_code = c.kapt_code WHERE c.apt_seq IN ({sl})""")
out['cx_rphase'] = select(db, f"SELECT apt_seq, region_name, phase, chg_12m, asof, sido_level FROM complex_region_phase WHERE apt_seq IN ({sl})")
# D3. 후보 단지 찾기 (⑦): 기준 시세가 있는 단지·면적 전체 + 급지·표시
out['cand'] = select(db, f"""SELECT m.apt_seq, m.area_group, coalesce(m.ref_10k, m.a5_est_10k) AS ref_10k, m.ref_10k IS NULL AS est, m.confidence, rp.phase, m.pattern, m.turnover_pct, c.apt_name, c.region_code, c.umd_name,
  c.build_year, k.households, g.grade, g.flag_rebuild, g.flag_gap, g.new_big_name, l.down_rank,
  rb.vl_rat, rb.land_per_hh, rb.use_zone, rz.stage, rz.stage_no, rz.gen_pct, rz.src AS zsrc, m.jeonse_10k, m.jeonse_n, m.reverse_risk, m.jeonse_24m_10k, m.jeonse_months, m.jeonse_excl, m.no_rebound, m.a5_from_ag
 FROM complex_metrics m JOIN complexes c USING (apt_seq)
 LEFT JOIN kapt_complexes k ON k.kapt_code = c.kapt_code
 LEFT JOIN complex_liquidity l ON l.apt_seq = m.apt_seq
 LEFT JOIN complex_rebuild rb ON rb.apt_seq = m.apt_seq
 LEFT JOIN complex_region_phase rp ON rp.apt_seq = m.apt_seq   -- ⑦ 국면 필터 = 지역 B1(R-ONE). 단지 B1 은 백테스트에서 예측력 없음(2026-10-20)
 LEFT JOIN LATERAL (SELECT z.stage, z.stage_no, z.gen_pct, z.src FROM complex_redev r JOIN redev_zone z USING (code)
                    WHERE r.apt_seq = m.apt_seq ORDER BY z.stage_no DESC NULLS LAST LIMIT 1) rz ON true
 LEFT JOIN {G} g ON g.region_code = c.region_code AND g.umd_name = c.umd_name
 WHERE (m.ref_10k IS NOT NULL OR m.a5_est_10k IS NOT NULL) AND m.area_group BETWEEN 40 AND 135""")
# E. R-ONE 주간 지수 (rone_weekly, jobs/rone.py)
out['rone'] = select(db, """SELECT w.stat, w.cls_id, r.full_name, r.region_code, w.week_id, w.week_date::text d, w.value
 FROM rone_weekly w JOIN rone_regions r USING (cls_id)
 WHERE w.stat IN ('sale','jeonse') AND (r.region_code IS NOT NULL OR r.cls_id IN (50008, 50002))
   AND w.week_date >= (SELECT max(week_date) FROM rone_weekly) - 380""")
out['rone_series'] = select(db, """SELECT stat, cls_id, week_date::text d, value FROM rone_weekly
 WHERE stat IN ('sale','jeonse') AND cls_id IN (50008, 50002) ORDER BY week_date""")
# F. 시장 체크리스트 신호 (market_signals, jobs/market.py) + 거시 최근 25개월 (macro_monthly)
out['signals'] = select(db, "SELECT key, asof::text asof, value, state, detail FROM market_signals")
out['macro'] = select(db, """SELECT series, period, value FROM macro_monthly
 WHERE period >= to_char(now() - interval '26 months', 'YYYYMM') ORDER BY series, period""")
out['auction'] = select(db, """SELECT period_month, area_code, sale_ratio, source_url FROM auction_stats
 WHERE source = 'ggi_news' AND use_type = '아파트' ORDER BY period_month""")
# F3. 시군구 미분양(unsold_sgg) + 최근 24개월 민영 공고 분양가 ÷ 주변 시세(presale) + 앞으로 24개월 입주 예정(ipju_plan)
out['unsold'] = select(db, """
WITH lp AS (SELECT max(period) p FROM unsold_sgg),
u AS (SELECT sido, name, region_codes, unsold, unsold_done FROM unsold_sgg, lp WHERE period = lp.p),
u0 AS (SELECT sido, name, unsold AS u0 FROM unsold_sgg, lp WHERE period = to_char(to_date(lp.p, 'YYYYMM') - INTERVAL '12 months', 'YYYYMM')),
pr AS (SELECT u.sido, u.name, count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY ps.price_ratio) AS r,
         percentile_cont(0.5) WITHIN GROUP (ORDER BY ps.price_ratio_new) AS rn
       FROM u JOIN presale ps ON ps.region_code = ANY (string_to_array(u.region_codes, ',')) WHERE ps.price_ratio IS NOT NULL GROUP BY 1, 2),
ip AS (SELECT u.sido, u.name, sum(i.households) AS hh FROM u JOIN ipju_plan i ON i.region_code = ANY (string_to_array(u.region_codes, ','))
       WHERE i.move_in_ym BETWEEN to_char(now(), 'YYYYMM') AND to_char(now() + INTERVAL '23 months', 'YYYYMM') GROUP BY 1, 2)
SELECT (SELECT p FROM lp) AS period, u.sido, u.name, u.unsold, u0.u0, u.unsold_done, pr.n, pr.r, pr.rn, ip.hh
FROM u LEFT JOIN u0 USING (sido, name) LEFT JOIN pr USING (sido, name) LEFT JOIN ip USING (sido, name)
WHERE u.region_codes IS NOT NULL ORDER BY u.unsold DESC""")
# H4 역 단위: 철도 사업 역(기존 좌표가 있는 역) 700m 안 단지 (📖 역세권 p.220)
PS = """(SELECT p.name, p.status, s.name AS st, s.lat, s.lng FROM transit_projects p
  CROSS JOIN unnest(string_to_array(p.stations, ',')) u(n) JOIN station s ON s.name = u.n)"""
NEAR = "c.lat IS NOT NULL AND abs(c.lat - ps.lat) < 0.007 AND abs(c.lng - ps.lng) < 0.009 AND 111320 * sqrt(power(c.lat - ps.lat, 2) + power((c.lng - ps.lng) * 0.7934, 2)) <= 700"
out['cx_proj'] = select(db, f"""SELECT c.apt_seq, ps.name, ps.status, ps.st,
  round(111320 * sqrt(power(c.lat - ps.lat, 2) + power((c.lng - ps.lng) * 0.7934, 2))) AS m
 FROM complexes c JOIN {PS} ps ON {NEAR} WHERE c.apt_seq IN ({sl}) ORDER BY 1, 5""")
out['cand_proj'] = select(db, f"""SELECT DISTINCT c.apt_seq FROM complexes c JOIN {PS} ps ON {NEAR} WHERE ps.status IN ('착공', '확정')""")
out['price_bands'] = __import__('jobs.market', fromlist=['price_bands']).price_bands(db)
# 지역 월별 (region_monthly, jobs/region_stats.py): 소비심리 2년, 전세가율 서울·수도권 2년 + 시군구 최신, 예시 단지 시군구 인구(12월)
out['region_monthly'] = select(db, f"""SELECT series, region, period, value FROM region_monthly
 WHERE (series IN ('sentiment', 'jeonse_ratio') AND region IN ('11', '28', '41', 'SUDO', 'KR') AND period >= to_char(now() - interval '26 months', 'YYYYMM'))
    OR (series = 'jeonse_ratio' AND period = (SELECT max(period) FROM region_monthly WHERE series = 'jeonse_ratio'))
    OR (series LIKE 'pop_%' AND period LIKE '%12' AND region IN (SELECT DISTINCT split_part(s, '-', 1) FROM unnest(ARRAY[{sl}]) s))
 ORDER BY series, region, period""")
# 풍선효과 (balloon, jobs/balloon.py)
out['balloon'] = select(db, """SELECT event_date::text e, region_code rc, grp, chg_13w, chg_26w, weeks_now, chg_now, outsider_before ob, outsider_after oa,
  seoul_before sb, seoul_after sa FROM balloon ORDER BY event_date, grp, chg_now DESC""")
out['balloon_path'] = select(db, "SELECT event_date::text e, grp, week, median_chg m, n FROM balloon_path ORDER BY event_date, grp, week")
from collector.policy import upcoming as _upcoming   # 다가오는 정책 일정(만료·마감)
out['v2_upcoming'] = [[d.isoformat(), k, t] for d, k, t, _ in sorted(_upcoming(__import__('datetime').date.today(), 800))]   # 2026-12-12: 800일(생애최초 감면 2028년 말까지 보이게), 날짜순
from collector.deadline import calc_dues as _calc_dues   # 예산 계산에 쓰는 값의 기한(2026-12-24 마감일 감시): 지났는데 남아 있으면 화면에 '확인 필요'
out['v2_due'] = _calc_dues()
out['policy_events'] = select(db, "SELECT event_date::text d, kind, title, source FROM policy_events ORDER BY event_date")
# 뉴스로 자동 추가한 정책(0082, status='auto'): 정책 목록에 같이. official 이 있으면 공식 보도자료 확인됨
out['policy_auto'] = select(db, "SELECT first_date::text d, kind, title, (official IS NOT NULL) ok FROM policy_news WHERE status = 'auto' ORDER BY first_date")
# 청약 일정(0095, 2026-12-11 사용자 15번 '넣을 수 있는 청약'): 수도권 공고 중 접수가 아직 안 끝난 것(일정 칸이 없으면 공고 30일 안). 임대는 뺌.
# [번호, 이름, 주소, 민영/국민, 공급 세대, 공고일, 특공 시작, 특공 끝, 1순위 시작, 1순위 끝, 발표, 청약홈 링크, 59형 최고가, 84형 최고가, 생애최초 세대, 특공 세대, 접수 시작, 접수 끝]
try:
    out['v2_apt'] = [[r['h'], r['nm'], r['ad'], r['ty'], r['hh'], r['nd'], r['ss'], r['se'], r['rs'], r['re'], r['w'], r['u'], r['p59'], r['p84'], r['lf'], r['sp'], r['cs'], r['ce']]
                     for r in select(db, """SELECT house_no h, name nm, address ad, dtl_type ty, households hh, notice_date::text nd, sp_start::text ss, sp_end::text se,
  coalesce(r1_start, rcept_start)::text rs, coalesce(r1_end, rcept_end)::text re, win_date::text w, url u, price59_10k p59, price84_10k p84, lfe_first lf, sp_total sp,
  rcept_start::text cs, rcept_end::text ce
FROM presale WHERE sched_at IS NOT NULL AND (rent_type IS NULL OR rent_type NOT LIKE '%임대%')
  AND coalesce(rcept_end, r1_end, sp_end, notice_date + 30) >= (now() AT TIME ZONE 'Asia/Seoul')::date
ORDER BY coalesce(sp_start, r1_start, rcept_start, notice_date) LIMIT 60""")]
except Exception as e:   # 0095 적용 전이면 빈 목록(화면 카드 숨김)
    print(f"  v2_apt 건너뜀: {type(e).__name__}", file=sys.stderr)
    out['v2_apt'] = []
# 청약 분양가 비교(2026-12-12 사용자, 리치고 청약 목록의 '주변보다 N 저렴/비쌈' 참고): 공고 주소의 시군구에서 같은 평형(59 = 58~60㎡, 84 = 83~85㎡)
# 기준 시세 중앙값. 🔧 준공 10년 이내 단지가 3곳 이상이면 그 값(신축끼리), 아니면 시군구 전체(연식 섞임, 화면에 그렇게 적음). 3곳 미만이면 비교 안 함.
# v2_apt 행 끝에 [59 비교, 84 비교] = [중앙값, 단지 수, 'new'|'all'] 또는 null. 분양가는 그 평형 최고가(청약홈)라 '최고 분양가 기준'
APT_REF_YEARS, APT_REF_MIN = 10, 3
def _apt_rc(addr, rc):
    if rc and rc in REGIONS:
        return rc
    t = re.sub(r'^(서울|인천|경기)\S*', r'\1', (addr or '').strip()).split()
    names = {v: k for k, v in REGIONS.items()}
    for n in (3, 2):
        k = ' '.join(t[:n])
        if k in names:
            return names[k]
    return None
try:
    _rcs = {r['h']: _apt_rc(r['ad'], r['rc']) for r in select(db, "SELECT house_no h, address ad, region_code rc FROM presale WHERE house_no IN ("
                                                             + (','.join(f"'{x[0]}'" for x in out['v2_apt']) or "''") + ")")}
    _want = sorted({v for v in _rcs.values() if v})
    _ref = {}
    if _want:
        _y0 = __import__('datetime').date.today().year - APT_REF_YEARS
        for r in select(db, f"""SELECT c.region_code rc, CASE WHEN m.area_group BETWEEN 58 AND 60 THEN 59 ELSE 84 END ag,
  count(*) FILTER (WHERE c.build_year >= {_y0}) nn, percentile_cont(0.5) WITHIN GROUP (ORDER BY m.ref_10k) FILTER (WHERE c.build_year >= {_y0}) rn,
  count(*) na, percentile_cont(0.5) WITHIN GROUP (ORDER BY m.ref_10k) ra
 FROM complex_metrics m JOIN complexes c USING (apt_seq)
 WHERE m.ref_10k IS NOT NULL AND (m.area_group BETWEEN 58 AND 60 OR m.area_group BETWEEN 83 AND 85) AND c.region_code IN ({','.join(f"'{x}'" for x in _want)})
 GROUP BY 1, 2"""):
            v = [round(float(r['rn'])), r['nn'], 'new'] if r['nn'] >= APT_REF_MIN else [round(float(r['ra'])), r['na'], 'all'] if r['na'] >= APT_REF_MIN else None
            _ref[(r['rc'], r['ag'])] = v
    for x in out['v2_apt']:
        rc = _rcs.get(x[0])
        x += [_ref.get((rc, 59)), _ref.get((rc, 84))]
    print(f"  청약 분양가 비교: {sum(1 for x in out['v2_apt'] if x[18] or x[19])}/{len(out['v2_apt'])}건", file=sys.stderr)
except Exception as e:
    print(f"  청약 분양가 비교 건너뜀: {type(e).__name__}", file=sys.stderr)
# 정책 발표 감지(0067): 확인 대기 후보(정책 이력에 없는 것)
from collector.policy_news import announce_title as _announce   # 2026-12-24: 제목이 발표인 기사가 있는 후보만, 그 기사를 보임
out['v2_pnews'] = []
for r in select(db, "SELECT kind, first_date::text d, n_press n, regions, articles FROM policy_news "
                    "WHERE status = 'new' AND known IS NULL AND first_date > current_date - 30 ORDER BY first_date DESC"):
    arts = (json.loads(r['articles']) if isinstance(r['articles'], str) else r['articles']) or []
    t = _announce(r['kind'], [x.get('t') or '' for x in arts])
    if t:
        out['v2_pnews'].append({**{k: r[k] for k in ('kind', 'd', 'n', 'regions')}, 'a': next(x for x in arts if x.get('t') == t)})
# G. 유동성·소득·집값 (G1): 2005년부터 전체
out['g1'] = select(db, """SELECT series, period, value FROM macro_monthly
 WHERE series IN ('m2', 'household_income', 'apt_kb_nat', 'apt_kb_seoul', 'base_rate') AND period >= '2004' ORDER BY series, period""")
# G2. 주담대·기준금리 전체(PC 심리·거래 그래프, 2001년부터)
out['rates'] = select(db, """SELECT series, period, value FROM macro_monthly
 WHERE series IN ('mortgage_rate', 'base_rate') AND period >= '2000' ORDER BY series, period""")
# H. E6 갈아타기 격차: 단지별 전용 84~85㎡(면적군 84·85) 중개·비해제·1층 제외 분기 중앙가. 과거 파일(2020~2024-09) + DB(2024-10~)
import glob, gzip, csv as _csv
from statistics import median as _med
_q = lambda ym: f"{ym[:4]}Q{(int(ym[4:6]) - 1) // 3 + 1}"
_v: dict = {}
_v59: dict = {}   # 시안 v2: 59㎡(면적군 59·60)도 같은 방법으로
for f in sorted(glob.glob(os.path.join((os.environ.get('HC_ARCHIVE') or '').removeprefix('dir:') or str(ROOT / 'data/archive'), 'deals_hist_*.csv.gz'))):
    for r in _csv.DictReader(gzip.open(f, 'rt', encoding='utf-8')):
        if r['is_cancelled'] in ('1', 'True', 'true') or r['deal_type'] != '중개' or r.get('floor') == '1' or not r['area_m2']:
            continue
        _ag = math.floor(float(r['area_m2']))
        if _ag in (84, 85):
            _v.setdefault((r['apt_seq'], _q(r['contract_month'])), []).append(int(r['price_10k']))
        elif _ag in (59, 60):
            _v59.setdefault((r['apt_seq'], _q(r['contract_month'])), []).append(int(r['price_10k']))
e6 = {}
for (a, q), v in _v.items():
    e6.setdefault(a, {})[q] = _med(v)
for r in select(db, """SELECT apt_seq, substr(contract_month,1,4)||'Q'||((substr(contract_month,5,2)::int-1)/3+1) q,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY price_10k) p FROM deals
  WHERE NOT is_cancelled AND deal_type = '중개' AND floor IS DISTINCT FROM 1 AND area_group IN (84, 85) GROUP BY 1, 2"""):
    e6.setdefault(r['apt_seq'], {})[r['q']] = float(r['p'])
out['e6'] = e6
_e59 = {}
for (a, q), v in _v59.items():
    _e59.setdefault(a, {})[q] = _med(v)
for r in select(db, """SELECT apt_seq, substr(contract_month,1,4)||'Q'||((substr(contract_month,5,2)::int-1)/3+1) q,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY price_10k) p FROM deals
  WHERE NOT is_cancelled AND deal_type = '중개' AND floor IS DISTINCT FROM 1 AND area_group IN (59, 60) GROUP BY 1, 2"""):
    _e59.setdefault(r['apt_seq'], {})[r['q']] = float(r['p'])
# 등기 전 신축·분양 단지: 매매가 없는 분기만 분양권·입주권 거래(중개·1층 제외) 중앙가로 채운다. 입주권은 추가분담금이 빠진 값이라 낮게 나올 수 있다
_qr: dict = {}
for r in select(db, """SELECT coalesce(apt_seq, pc_seq) s, to_char(contract_date, 'YYYY') || 'Q' || extract(quarter FROM contract_date) q,
  CASE WHEN area_group IN (84, 85) THEN 84 ELSE 59 END ag, percentile_cont(0.5) WITHIN GROUP (ORDER BY price_10k) p FROM right_deals
  WHERE NOT is_cancelled AND deal_type = '중개' AND floor IS DISTINCT FROM 1 AND area_group IN (84, 85, 59, 60) AND coalesce(apt_seq, pc_seq) IS NOT NULL GROUP BY 1, 2, 3"""):
    tgt = e6 if r['ag'] == 84 else _e59
    if r['q'] not in tgt.setdefault(r['s'], {}):
        tgt[r['s']][r['q']] = float(r['p'])
        _qr.setdefault(r['s'], set()).add(r['q'])
out['v2_qr'] = {k: sorted(v) for k, v in _qr.items()}   # 단지 → 분양권·입주권으로 채운 분기
out['v2_q84'] = e6
out['v2_q59'] = _e59
# 상세 '매매·전세 흐름'(2026-12-12): 단지·면적군(59 = 59·60, 84 = 84·85) 분기 전세 중앙값. 새 계약만(갱신은 5% 상한이라 시세보다 낮음),
# 새 계약이 없는 분기·신규/갱신 구분 전 달은 전체. 월 중앙값을 건수만큼 겹쳐 다시 중앙값. DB(rent_monthly 최근 17개월) + rentsum 파일(그 전)
def _jq():
    from jobs.rent_archive import iter_sums as _it
    acc: dict = {}
    def add(s, ag, m, n, md, nn, nmd):
        g = 84 if ag in (84, 85) else 59 if ag in (59, 60) else None
        if g is None:
            return
        a = acc.setdefault((s, g, _q(m)), [[], []])
        if n and md:
            a[0] += [md] * n
        if nn and nmd:
            a[1] += [nmd] * nn
    rows = select(db, """SELECT apt_seq, area_group, contract_month, n_jeonse, jeonse_median_10k, n_jeonse_new, jeonse_new_median_10k
     FROM rent_monthly WHERE area_group IN (59, 60, 84, 85) AND contract_month >= '202110'""")
    first = min((r['contract_month'] for r in rows), default='999999')
    for r in rows:
        add(r['apt_seq'], r['area_group'], r['contract_month'], r['n_jeonse'], r['jeonse_median_10k'], r['n_jeonse_new'], r['jeonse_new_median_10k'])
    _i = lambda v: int(v) if v not in ('', None) else None
    for r in _it(_store, [x['region_code'] for x in select(db, "SELECT DISTINCT region_code FROM complexes ORDER BY 1")], since='202110'):
        if r['contract_month'] < first and r['area_group'] in ('59', '60', '84', '85'):
            add(r['apt_seq'], int(r['area_group']), r['contract_month'], _i(r['n_jeonse']), _i(r['jeonse_median_10k']), _i(r['n_jeonse_new']), _i(r['jeonse_new_median_10k']))
    out = {59: {}, 84: {}}
    for (s, g, q), (al, nw) in acc.items():
        v = nw or al
        if v:
            out[g].setdefault(s, {})[q] = _med(v)
    return out
_jqv = _jq()
out['v2_j84'], out['v2_j59'] = _jqv[84], _jqv[59]
# 매물 소진 기간(2026-12-26): 최근 1년 중개 거래 건수(해제 제외), 단지 → {면적군: 건수}. 관심 단지만 넣으면 공개 파일에 목록이 드러나 모든 단지를 넣는다
_y1: dict = {}
for r in select(db, """SELECT apt_seq s, area_group ag, count(*) n FROM deals
  WHERE NOT is_cancelled AND deal_type = '중개' AND contract_date > current_date - 365 AND area_group BETWEEN 48 AND 101 GROUP BY 1, 2 ORDER BY 1, 2"""):
    _y1.setdefault(r['s'], {})[r['ag']] = r['n']
out['v2_y1'] = _y1
# v2_fl = {단지: [[면적군, 반년 가운데값, 창 안 거래 수, 첫~끝 날 수, 반년 거래 수]]} 기준 시세 창(ref_days) 거래가 14일 🔧 안에 몰리고 반년 가운데값보다 5% 🔧 넘게 높은 곳.
# 기준 시세는 안 바꿈: 과거 시험(2021~2026, 14일 안에 몰리며 5% 넘게 높던 때)에서 60일 가운데값이 반년보다 다음 3개월 거래를 더 잘 맞힘 → 화면에 알림만
def _fl():
    o = {}
    for r in select(db, """SELECT m.apt_seq a, m.area_group g, m.m6_10k m6, m.m6_n n, count(*) k, max(d.contract_date) - min(d.contract_date) sp
        FROM complex_metrics m JOIN deals d ON d.apt_seq = m.apt_seq AND d.area_group = m.area_group
        WHERE m.ref_10k >= m.m6_10k * 1.05 AND d.deal_type = '중개' AND NOT d.is_cancelled AND d.floor IS DISTINCT FROM 1 AND d.contract_date > m.asof - m.ref_days
        GROUP BY 1, 2, 3, 4 HAVING max(d.contract_date) - min(d.contract_date) <= 14 ORDER BY 1, 2"""):
        o.setdefault(r['a'], []).append([r['g'], r['m6'], r['k'], int(r['sp']), r['n']])
    return o
out['v2_fl'] = _fl()
# 동네 환금성(2026-12-27, 시장 → 환금성): 최근 1년에 100집 중 팔린 집. 계산 collector/sellpace.py. 관심 단지가 드러나지 않게 수도권 모든 동네·단지를 넣는다
def _lq():
    from datetime import date as _d
    from collector.sellpace import build, shift
    cx = {r['s']: (int(r['h']), r['u'], r['z']) for r in select(db, """SELECT c.apt_seq s, c.lifezone_id z, k.households h, to_char(k.use_date::date, 'YYYYMM') u
      FROM complexes c JOIN kapt_complexes k USING (kapt_code) WHERE c.lifezone_id IS NOT NULL AND k.households > 0""")}
    sold: dict = {}
    first = '999999'
    for r in select(db, """SELECT s, string_agg(m || ':' || n, ',') v, min(m) f FROM (SELECT apt_seq s, contract_month m, count(*) n FROM deals
      WHERE NOT is_cancelled AND deal_type = '중개' GROUP BY 1, 2) t GROUP BY 1"""):
        first = min(first, r['f'])
        if r['s'] in cx:
            sold[r['s']] = {m: int(n) for m, n in (x.split(':') for x in r['v'].split(','))}
    for f in sorted(glob.glob(os.path.join((os.environ.get('HC_ARCHIVE') or '').removeprefix('dir:') or str(ROOT / 'data/archive'), 'deals_hist_*.csv.gz'))):
        for r in _csv.DictReader(gzip.open(f, 'rt', encoding='utf-8')):
            m = r['contract_month']
            if m < first and r['apt_seq'] in cx and r['deal_type'] == '중개' and r['is_cancelled'] not in ('1', 'True', 'true'):
                q = sold.setdefault(r['apt_seq'], {})
                q[m] = q.get(m, 0) + 1
    names = {r['z']: r['n'] for r in select(db, "SELECT zone_id z, name n FROM lifezone")}
    return build(cx, sold, names, shift(_d.today().strftime('%Y%m'), -2))
out['v2_lq'] = _lq()
# 관심 목록 작은 그래프 대체(2026-12-11 사용자: '추이만 보면 되니 59가 없으면 24~29평 값으로'). 최근 8분기(2024Q4~, DB 안)
# 59·60㎡ 와 전용 61~74㎡(공급 약 25~29평) 면적군별 분기 중앙가. build_v2 가 59㎡ 시계열이 없는 단지만 골라 넣는다. E6 격차·상승률 계산엔 안 씀
out['v2_q59x'] = select(db, """SELECT apt_seq s, CASE WHEN area_group IN (59, 60) THEN 59 ELSE area_group END ag,
  substr(contract_month,1,4)||'Q'||((substr(contract_month,5,2)::int-1)/3+1) q, percentile_cont(0.5) WITHIN GROUP (ORDER BY price_10k) p FROM deals
  WHERE NOT is_cancelled AND deal_type = '중개' AND floor IS DISTINCT FROM 1 AND area_group BETWEEN 59 AND 74 AND contract_month >= '202410' GROUP BY 1, 2, 3""")
out['e6_names'] = select(db, "SELECT apt_seq, apt_name, region_code, umd_name FROM complexes")
# E6 서버 계산 갈아타기 목표 후보 (e6_targets, jobs/gap.py)
out['e6_targets'] = select(db, "SELECT apt_seq, rank, target_seq, ratio_now, gap_pct, dist_m FROM e6_targets ORDER BY apt_seq, rank")
# 시안 v2 (template_v2.html): 주간 시계열·후보 단지 위치·최근 90일 거래·주변 시설 좌표·정비구역 전체
out['v2_wk'] = select(db, """SELECT cls_id, week_date::text d, value v FROM rone_weekly WHERE stat = 'sale' AND cls_id IN (50008, 50002)
 AND week_date >= '2023-06-01' ORDER BY 1, 2""")
# 매수심리(2026-11-21 사용자): R-ONE 주간 매매수급지수. 구 단위는 발표 안 함 → 강동은 동남권(50015). [날짜, 값]
# 지역별 D5(2026-11-26): jobs/market.py D5 와 같은 기간(신고 기한 지난 마지막 3개월 vs 1년 전 같은 3개월), 시군구별
def _rentp():
    from datetime import date as _d, timedelta as _td
    from collector.market import _shift
    lc = ((_d.today().replace(day=1) - _td(days=1)).replace(day=1) - _td(days=1)).strftime("%Y%m")
    ms = [_shift(lc, -k) for k in (2, 1, 0)]; pv = [_shift(m, -12) for m in ms]
    q = lambda mm: {r['rc']: r for r in select(db, "SELECT region_code rc, sum(n_jeonse_new) nn, sum(n_jeonse_renew) nr, sum(n_wolse) nw, sum(n_jeonse) nj "
                                                    f"FROM rent_region_month WHERE contract_month IN ({', '.join(repr(m) for m in mm)}) GROUP BY 1")}
    a, b = q(ms), q(pv)
    return {'m': [ms[0], ms[-1]], 'v': {rc: [int(r['nn']), int(b[rc]['nn']), int(r['nr']), int(r['nw']), int(r['nj']), int(b[rc]['nw']), int(b[rc]['nj'])]
                                        for rc, r in a.items() if rc in b and b[rc]['nn']}}
out['v2_rentp'] = _rentp()
# 시장 탭 '흐름'(2026-11-29 사용자 승인): 동네별 대장권 3달 흐름 (collector/flow.py). 시나리오 점검(서울 금액대 pb)은 2026-12-05 사용자 요청으로 지움
def _flow():
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _Z
    from collector import flow as _F
    today = _dt.now(_Z('Asia/Seoul')).date(); w = _F.windows(today)
    seqs = sorted({s for g in _F.GROUPS for s in g[5]})
    base = "deal_type = '중개' AND NOT is_cancelled AND floor IS DISTINCT FROM 1"
    lead = select(db, f"""SELECT apt_seq, area_m2, area_group, contract_month, price_10k FROM deals WHERE {base}
      AND apt_seq IN ({','.join("'" + s + "'" for s in seqs)}) AND contract_month >= '{w['y'][0]}'""")
    return {'lead': _F.lead_rows(lead, today), 'w': w}
out['v2_flow'] = _flow()
# 상세 탭 '주변 하락 레이스'(2026-12-02, collector/race.py): {단지: [면적군, 변화 %, 최고가, 최고 YYMM, 최근가, 최근 YYMMDD]}
from collector import race as _race
from datetime import datetime as _dtr
from zoneinfo import ZoneInfo as _Zr
out['v2_race'] = _race.rows_to_map(select(db, _race.sql(_dtr.now(_Zr('Asia/Seoul')).date())))
out['v2_supply'] = {nm: [[r['d'], round(float(r['v']), 1)] for r in select(db, f"SELECT week_date::text d, value v FROM rone_weekly WHERE stat = 'sale_supply' AND cls_id = {cid} ORDER BY 1")]
                    for nm, cid in (('서울', 50008), ('수도권', 50002), ('동남권', 50015))}
# 매수심리 카드 'KB 매수우위' 보기(2026-12-18 사용자, jobs/kb.py → kb_weekly 0097). 강남11개구 = 한강 이남(강동 포함)
out['v2_kbbuy'] = {nm: [[r['d'], round(float(r['v']), 1)] for r in select(db, f"SELECT week_date::text d, value v FROM kb_weekly WHERE series = 'buyer' AND region = {lit(nm)} ORDER BY 1")]
                   for nm in ('서울', '강남11개구', '강북14개구', '경기')}   # 경기 = 시장 탭 전환 칸(경기 시·생활권)
# 시장 탭 큰 그래프 지역 선택(2026-12-18 사용자). 어느 지역을 보일지는 화면 기록(v2-mkregs, 비공개)이 정함 → 여기선 전부 싣는다
# v2_wkr = {'d': [주], 'v': {시군구: [지수]}} 부동산원 주간 매매지수(2023-06~)
def _wkr():
    rows = select(db, """SELECT g.region_code rc, w.week_date::text d, w.value v FROM rone_weekly w JOIN rone_regions g USING (cls_id)
      WHERE w.stat = 'sale' AND g.region_code IS NOT NULL AND w.week_date >= '2023-06-01' ORDER BY 2""")
    ds = sorted({r['d'] for r in rows}); ix = {d: i for i, d in enumerate(ds)}; v = {}
    for r in rows:
        v.setdefault(r['rc'], [None] * len(ds))[ix[r['d']]] = round(float(r['v']), 3)
    return {'d': ds, 'v': v}
out['v2_wkr'] = _wkr()
# v2_wkj = {'d': [최근 30주], 'v': {시군구 | 'seoul': [전세 지수]}} 부동산원 주간 전세지수. 하락 전환 칸 '전세 내림세'(C5 대세 하락은 전세도 함께 무너짐,
# 2026-12-18 백테스트: 매매 내림세 + 전세 내림세 26/42 맞음, 매매·KB·전세 3개 = 27/37 — indicators.md B1 줄)
def _wkj():
    rows = select(db, """SELECT CASE WHEN w.cls_id = 50008 THEN 'seoul' ELSE g.region_code END rc, w.week_date::text d, w.value v
      FROM rone_weekly w JOIN rone_regions g USING (cls_id)
      WHERE w.stat = 'jeonse' AND (g.region_code IS NOT NULL OR w.cls_id = 50008)
        AND w.week_date >= (SELECT max(week_date) FROM rone_weekly WHERE stat = 'jeonse') - 7 * 29 ORDER BY 2""")
    ds = sorted({r['d'] for r in rows}); ix = {d: i for i, d in enumerate(ds)}; v = {}
    for r in rows:
        v.setdefault(r['rc'], [None] * len(ds))[ix[r['d']]] = round(float(r['v']), 3)
    return {'d': ds, 'v': v}
out['v2_wkj'] = _wkj()
# v2_lzm = {생활권: [이름, [[월, 값]]]} 실거래로 만든 월간 흐름(공식 지수가 없는 신도시 등). 값 = 단지·면적별 전체 기간 중앙값 대비 가격 비율의
# 3개월 이동 중앙값 × 100(중개·비해제·1층 제외, 단지·면적 3건+, 창 안 20건+). 최근 달은 신고 기한(30일) 전이라 바뀔 수 있음 🔧
def _lzm():
    nm = {r['zone_id']: r['name'] for r in select(db, "SELECT zone_id, name FROM lifezone")}
    o = {}
    for r in select(db, """WITH d AS (SELECT c.lifezone_id z, d.apt_seq, d.area_group g, to_date(d.contract_month, 'YYYYMM') m, d.price_10k::float p
        FROM deals d JOIN complexes c USING (apt_seq) WHERE d.deal_type = '중개' AND NOT d.is_cancelled AND d.floor IS DISTINCT FROM 1 AND c.lifezone_id IS NOT NULL),
      b AS (SELECT apt_seq, g, percentile_cont(0.5) WITHIN GROUP (ORDER BY p) bp FROM d GROUP BY 1, 2 HAVING count(*) >= 3),
      r AS (SELECT d.z, d.m, d.p / b.bp ratio FROM d JOIN b USING (apt_seq, g)),
      ms AS (SELECT DISTINCT m FROM r)
      SELECT r.z, to_char(ms.m, 'YYYY-MM-DD') m, percentile_cont(0.5) WITHIN GROUP (ORDER BY r.ratio) * 100 v
      FROM ms JOIN r ON r.m BETWEEN ms.m - interval '2 months' AND ms.m GROUP BY 1, 2 HAVING count(*) >= 20 ORDER BY 1, 2"""):
        o.setdefault(r['z'], [nm.get(r['z'], r['z']), []])[1].append([r['m'], round(float(r['v']), 1)])
    return {z: x for z, x in o.items() if len(x[1]) >= 6}
out['v2_lzm'] = _lzm()
# v2_lzp = {생활권: [[시군구, 단지 수]]} 전환 칸 대체 지수(2026-12-18 사용자: 위례는 지수 뭘로). 생활권 단지가 그 시군구 단지의 5% 이상인 곳만 🔧
# (위례: 성남 수정 15.8%·하남 9.2% 넣고 송파 2.7% 뺌 — 송파 지수는 잠실 등이 대부분). 화면에서 단지 수 가중 평균
def _lzp():
    o = {}
    for r in select(db, """WITH t AS (SELECT region_code rc, count(*) n FROM complexes GROUP BY 1)
      SELECT c.lifezone_id z, c.region_code rc, count(*) nz FROM complexes c JOIN t ON t.rc = c.region_code
      WHERE c.lifezone_id IS NOT NULL GROUP BY 1, 2, t.n HAVING count(*) * 100.0 / t.n >= 5 ORDER BY 1, 3 DESC"""):
        o.setdefault(r['z'], []).append([r['rc'], int(r['nz'])])
    return o
out['v2_lzp'] = _lzp()
# v2_a4g = {묶음: [최근 4주 %, 그 전 4주 %, 최근 4주 건수]} 급매 비중 A4(jobs/market.py 와 같은 정의)를 한강 이남 11개 구 / 강북 14개 구로.
# 구 하나는 4주 26~30건이라 1건에 4%p 흔들림 → KB 매수우위와 같은 묶음(2026-12-18 사용자)
_GN11 = ('11500', '11530', '11545', '11560', '11590', '11620', '11650', '11680', '11710', '11740', '11470')
# 2026-12-19 사용자: 위례를 동남권으로 보면 강동·송파도 같아야 → 서초·강남·송파·강동은 동남권 4개 구 묶음(4주 60~70건, 1건 1.5%p 🔧)
_DN4 = ('11650', '11680', '11710', '11740')
def _a4g():
    from datetime import datetime as _dt4
    from zoneinfo import ZoneInfo as _Z4
    t = _dt4.now(_Z4('Asia/Seoul')).date().isoformat()
    gn = ', '.join(f"'{x}'" for x in _GN11)
    dn = ', '.join(f"'{x}'" for x in _DN4)
    rows = select(db, f"""WITH r AS (
        SELECT g.g, d.apt_seq, d.area_group, d.contract_date, d.price_10k FROM deals d
        CROSS JOIN LATERAL (SELECT CASE WHEN d.region_code IN ({gn}) THEN '강남11' ELSE '강북14' END g
                            UNION ALL SELECT '동남4' WHERE d.region_code IN ({dn})) g
        WHERE d.region_code LIKE '11%' AND NOT d.is_cancelled AND d.deal_type = '중개' AND d.floor IS DISTINCT FROM 1 AND d.contract_date > '{t}'::date - 56),
      p AS (SELECT r.g, r.contract_date, r.price_10k, x.ref, x.n FROM r CROSS JOIN LATERAL (
        SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY b.price_10k) AS ref, count(*) AS n FROM deals b
        WHERE b.apt_seq = r.apt_seq AND b.area_group = r.area_group AND NOT b.is_cancelled AND b.deal_type = '중개' AND b.floor IS DISTINCT FROM 1
          AND b.contract_date < r.contract_date AND b.contract_date >= r.contract_date - 90) x)
      SELECT g, (contract_date > '{t}'::date - 28) AS cur, count(*) FILTER (WHERE n >= 3) AS total,
             count(*) FILTER (WHERE n >= 3 AND price_10k <= ref * 0.95) AS gm FROM p GROUP BY 1, 2""")
    o = {}
    for g in ('강남11', '강북14', '동남4'):
        c = next((r for r in rows if r['g'] == g and r['cur']), None); p = next((r for r in rows if r['g'] == g and not r['cur']), None)
        if c and c['total'] and p and p['total']:
            o[g] = [round(c['gm'] * 100.0 / c['total'], 1), round(p['gm'] * 100.0 / p['total'], 1), int(c['total'])]
    return o
out['v2_a4g'] = _a4g()
# v2_lza = {생활권: '강남11'|'강북14'} 서울 쪽 단지가 생활권 단지의 20% 이상이면 그 생활권 급매 칸에 쓸 묶음(가장 많은 서울 구 기준) 🔧
# 2026-12-19 사용자 '위례 급매가 왜 서울?': 위례 39단지 중 송파 12 → 이남. 위례만 따로는 4주 12건이라 1건에 8%p 흔들림
def _lza():
    o = {}
    for r in select(db, """WITH z AS (SELECT lifezone_id z, region_code rc, count(*) n FROM complexes WHERE lifezone_id IS NOT NULL GROUP BY 1, 2),
      t AS (SELECT z, sum(n) tot, sum(n) FILTER (WHERE rc LIKE '11%') seoul FROM z GROUP BY 1)
      SELECT DISTINCT ON (z.z) z.z, z.rc FROM z JOIN t USING (z) WHERE z.rc LIKE '11%' AND t.seoul * 100.0 / t.tot >= 20
      ORDER BY z.z, z.n DESC"""):
        o[r['z']] = '동남4' if r['rc'] in _DN4 else '강남11' if r['rc'] in _GN11 else '강북14'
    return o
out['v2_lza'] = _lza()
PK = "CASE WHEN k.households > 0 AND (k.parking_ground IS NOT NULL OR k.parking_under IS NOT NULL) THEN (coalesce(k.parking_ground, 0) + coalesce(k.parking_under, 0))::numeric / k.households END"
out['v2_info'] = {r['apt_seq']: [r['apt_name'], r['region_code'], r['umd_name'], r['lat'] and round(float(r['lat']), 5), r['lng'] and round(float(r['lng']), 5),
                   r['station_name'], r['station_m'], r['h2_cbd_min'], r['h2_ybd_min'], r['h2_gbd_min'], r['mart_name'], r['mart_m'], r['hosp_name'], r['hosp_m'],
                   r['mid_zone'], r['build_year'], r['hh'], r['park_name'], r['park_kind'], r['park_area'] and round(float(r['park_area'])), r['park_m'],
                   r['han_bank_m'], r['han_front'], r['han_block'],   # 21~23 한강변 추정(collector/hanbank.py, 2026-11-15)
                   r['pk'] and round(float(r['pk']), 2)]   # 24 세대당 주차(K-apt 지상+지하 ÷ 세대, 2026-12-12 사용자)
                  for r in select(db, """SELECT c.apt_seq, c.apt_name, c.region_code, c.umd_name, c.lat, c.lng, c.station_name, c.station_m, c.h2_cbd_min, c.h2_ybd_min,
 c.h2_gbd_min, c.mart_name, c.mart_m, c.hosp_name, c.hosp_m, c.mid_zone, c.build_year, k.households hh,
 c.park_name, c.park_kind, c.park_area, c.park_m, c.han_bank_m, c.han_front, c.han_block, {PK} pk FROM complexes c LEFT JOIN kapt_complexes k USING (kapt_code)
 WHERE c.apt_seq IN (SELECT apt_seq FROM complex_metrics WHERE ref_10k IS NOT NULL OR a5_est_10k IS NOT NULL)""".replace('{PK}', PK))}
# 시군구 단지 세대당 주차 중앙값(🔧 100세대 이상만, 0.1~5대 밖은 입력 오류로 뺌)
out['v2_park_rg'] = {r['rc']: round(float(r['m']), 2) for r in select(db, f"""SELECT c.region_code rc, percentile_cont(0.5) WITHIN GROUP (ORDER BY {PK}) m
 FROM complexes c JOIN kapt_complexes k USING (kapt_code) WHERE k.households >= 100 AND {PK} BETWEEN 0.1 AND 5 GROUP BY 1 HAVING count(*) >= 5""")}
# 검색용: 기준 시세가 없는 단지(거래가 적은 신축·소규모, 재건축 뒤 아직 매매 신고가 없는 곳)도 찾고 ♡ 할 수 있게.
# K-apt 등록 단지 또는 3년 안 매매 3건+. 재건축으로 K-apt 이름·사용승인이 바뀐 곳(예: 코오롱상가아파트 → 더샵강동센트럴시티)은 K-apt 이름으로도 찾는다
out['v2_srch'] = [[r['apt_seq'], r['apt_name'], r['kname'] if r['kname'] and r['kname'].replace(' ', '') != r['apt_name'].replace(' ', '') else None, r['region_code'], r['umd_name'],
                   r['by'], r['hh'], r['lp'], r['ld'], r['la'], r['n3'], r['lat'] and round(float(r['lat']), 5), r['lng'] and round(float(r['lng']), 5),
                   r['station_name'], r['station_m'], None, r['h2_cbd_min'], r['h2_ybd_min'], r['h2_gbd_min']]   # 16번째는 분양 단지 칸, 17~19 업무지구 분
                  for r in select(db, """SELECT c.apt_seq, c.apt_name, k.kapt_name kname, c.region_code, c.umd_name,
  GREATEST(c.build_year, extract(year FROM k.use_date)::int) "by", k.households hh,
  ld.price_10k lp, to_char(ld.contract_date, 'YYMMDD') ld, ld.area_group la, coalesce(n.n3, 0) n3, c.lat, c.lng, c.station_name, c.station_m, c.h2_cbd_min, c.h2_ybd_min, c.h2_gbd_min
 FROM complexes c LEFT JOIN kapt_complexes k USING (kapt_code)
 LEFT JOIN (SELECT apt_seq, count(*) n3 FROM deals WHERE NOT is_cancelled AND contract_date >= current_date - 1095 GROUP BY 1) n USING (apt_seq)
 LEFT JOIN LATERAL (SELECT price_10k, contract_date, area_group FROM deals d WHERE d.apt_seq = c.apt_seq AND NOT d.is_cancelled ORDER BY contract_date DESC LIMIT 1) ld ON true
 WHERE c.region_code ~ '^(11|28|41)' AND (c.kapt_code IS NOT NULL OR n.n3 >= 3)
   AND c.apt_seq NOT IN (SELECT apt_seq FROM complex_metrics WHERE ref_10k IS NOT NULL OR a5_est_10k IS NOT NULL)""")]
# 분양 단지(0070, 입주·등기 전이라 단지 목록에 없음): 분양권·입주권 거래로만 안다. 청약홈 분양정보(presale)와 이름이 맞으면 세대·입주 예정·좌표.
# 16번째 칸 = 입주 예정 YYYYMM(모르면 '?') → 화면은 '분양 단지'로 표시
out['v2_srch'] += [[r['pc_seq'], r['apt_name'], None, r['region_code'], r['umd_name'], None, r['hh'], None, None, None, r['n'],
                    r['lat'] and round(float(r['lat']), 5), r['lng'] and round(float(r['lng']), 5), None, None, r['mi'] or '?', None, None, None]
                   for r in select(db, """SELECT p.pc_seq, p.apt_name, p.region_code, p.umd_name, s.total_hh hh, s.move_in_ym mi,
  coalesce(s.lat, g.lat) lat, coalesce(s.lng, g.lng) lng,
  (SELECT count(*) FROM right_deals r WHERE r.pc_seq = p.pc_seq AND NOT r.is_cancelled) n
 FROM presale_complexes p LEFT JOIN presale s USING (house_no)   -- 연결은 jobs/right_deals.py match_presale(0071)
 LEFT JOIN LATERAL (SELECT avg(c.lat) lat, avg(c.lng) lng FROM complexes c      -- 청약홈에 없으면 같은 동 단지들의 가운데(근사)
   WHERE c.region_code = p.region_code AND c.umd_name = p.umd_name AND c.lat IS NOT NULL) g ON s.lat IS NULL
 WHERE p.apt_seq IS NULL""")]
# 분양 단지의 가까운 역(2026-12-27): 지번으로 찾은 좌표만. 동 가운데처럼 어림한 위치는 역 거리가 틀리므로 비워 둔다
def _pc_st():
    ex = {r['pc_seq'] for r in select(db, """SELECT p.pc_seq FROM presale_complexes p JOIN presale s USING (house_no)
      WHERE p.apt_seq IS NULL AND s.geo_method = 'jibun' AND s.lat IS NOT NULL""")}
    st = [{'name': s['name'], 'lat': float(s['lat']), 'lng': float(s['lng'])} for s in select(db, "SELECT name, lat, lng FROM station WHERE lat IS NOT NULL")]
    ac = select(db, "SELECT name, lat, lng, cbd_min, ybd_min, gbd_min FROM station_access")
    for r in out['v2_srch']:
        if r[0] in ex and r[11] and not r[13]:
            s, d = nearest(r[11], r[12], st)
            if s:
                r[13], r[14] = s['name'], d
                a = min((x for x in ac if x['name'] == s['name']), key=lambda x: dist_m(r[11], r[12], float(x['lat']), float(x['lng'])), default=None)
                if a:
                    r[16], r[17], r[18] = (door_min(d, a[k]) for k in ('cbd_min', 'ybd_min', 'gbd_min'))
_pc_st()
# 분양 단지가 나중에 단지 목록에 생겨 연결되면 화면의 관심 ♡ 를 옮긴다
out['v2_pmap'] = {r['pc_seq']: r['apt_seq'] for r in select(db, "SELECT pc_seq, apt_seq FROM presale_complexes WHERE apt_seq IS NOT NULL")}
# 재건축 뒤 새 단지 번호(0072): 옛 번호 → 새 번호. 화면은 관심·호가·임장 기록을 옮기고 옛 번호는 검색에서 뺀다
out['v2_pmap'].update({r['old_seq']: r['new_seq'] for r in select(db, "SELECT old_seq, new_seq FROM complex_successor")})
# 분양권·입주권 거래(0069, 단지 연결된 것, 해제 뺌) 1년: [단지, YYMMDD, 평형, 층, 가격, 1=입주권 0=분양권]. 신축·재건축은 등기 전까지 여기만 있다
out['v2_rights'] = [[r['s'], r['d'], r['ag'], r['fl'], r['p'], r['k']] for r in select(db, """SELECT coalesce(apt_seq, pc_seq) s, to_char(contract_date, 'YYMMDD') d, area_group ag,
 floor fl, price_10k p, CASE WHEN kind = '입주권' THEN 1 ELSE 0 END k FROM right_deals WHERE coalesce(apt_seq, pc_seq) IS NOT NULL AND NOT is_cancelled
 AND contract_date >= current_date - 365 ORDER BY 1, contract_date""")]
out['v2_deals'] = [[r['apt_seq'], r['d'], r['ag'], r['fl'], r['p'], r['dt']] for r in select(db, """SELECT apt_seq, to_char(contract_date, 'YYMMDD') d, area_group ag, floor fl,
 price_10k p, CASE WHEN deal_type = '직거래' THEN 1 ELSE 0 END dt FROM deals WHERE NOT is_cancelled AND contract_date >= current_date - 90
 AND area_group BETWEEN 40 AND 135 ORDER BY apt_seq, contract_date DESC""")]
out['v2_poi'] = {
  'st': [[r['name'], r['lines'], round(float(r['lat']), 5), round(float(r['lng']), 5)] for r in select(db, "SELECT name, lines, lat, lng FROM station WHERE lat IS NOT NULL")],
  'hosp': [[r['name'], r['kind'], round(float(r['lat']), 5), round(float(r['lng']), 5)] for r in select(db, "SELECT name, kind, lat, lng FROM hospital WHERE lat IS NOT NULL")],
  'mart': [[r['name'], r['brand'], round(float(r['lat']), 5), round(float(r['lng']), 5)] for r in select(db, "SELECT name, brand, lat, lng FROM mart WHERE lat IS NOT NULL")],
  # 중학교: [이름, 위도, 경도, 학생 수, 1년 전입, 전출] (학교알리미, jobs/infra.py midzone)
  'mid': [[r['name'], round(float(r['lat']), 5), round(float(r['lng']), 5), r['students'], r['mv_in'], r['mv_out']]
          for r in select(db, "SELECT name, lat, lng, students, mv_in, mv_out FROM mid_school WHERE lat IS NOT NULL ORDER BY school_id")],
  # 초등: [이름, 위도, 경도, 학생 수, 1년 전입, 전출] (학교알리미, 0078. 없으면 null)
  'elem': [[r['name'], round(float(r['lat']), 5), round(float(r['lng']), 5), r['students'], r['mv_in'], r['mv_out']]
           for r in select(db, "SELECT name, lat, lng, students, mv_in, mv_out FROM elem_school ORDER BY school_id")]}
# 단지 → 통학구역 배정 초등학교(가장 가까운 1곳)의 v2_poi.elem 순번 (jobs/infra.py elem, 0075)
_eix = {r['school_id']: i for i, r in enumerate(select(db, "SELECT school_id FROM elem_school ORDER BY school_id"))}
# 상세 지도를 열 수 있는 단지(v2_info·v2_srch)만 — 전부 넣으면 첫 화면 데이터가 약 90KB(압축) 늘어남
_open = set(out['v2_info']) | {r[0] for r in out['v2_srch']}
# 공시가격(2026-12-04 사용자: 계획 탭 '해마다 내는 세금'): {단지: [[면적군, 공시가격 중앙값(만원)], …]} — 59·84 언저리(57~62, 82~86)만.
# 원자료 = 국토부 주택 공시가격(공공데이터포털 3073746, jobs/gongsi.py → complex_gongsi 0091), 가장 최근 해
_gy = select(db, "SELECT max(year) y FROM complex_gongsi")
out['v2_gongsi'] = {'_y': _gy[0]['y'] if _gy else None}   # '_y' = 공시 기준 해
# [면적군, 올해 중앙값, 작년 같은 면적군 중앙값(없으면 null)] — 작년 값은 재산세 과세표준상한제(올해 과표 ≤ 작년 공시 × 비율 + 올해 과표 × 5%, 2026-12-05)
_gy0 = int(out['v2_gongsi']['_y'] or 0)
for r in select(db, f"SELECT a.apt_seq, a.area_group ag, a.med_10k, b.med_10k prev FROM complex_gongsi a LEFT JOIN complex_gongsi b "
                    f"ON b.apt_seq = a.apt_seq AND b.area_group = a.area_group AND b.year = {_gy0 - 1} WHERE a.year = {_gy0} "
                    "AND (a.area_group BETWEEN 57 AND 62 OR a.area_group BETWEEN 82 AND 86) ORDER BY 1, 2"):
    if r['apt_seq'] in _open:
        out['v2_gongsi'].setdefault(r['apt_seq'], []).append([r['ag'], r['med_10k'], r['prev']])
# 공시 파일에 없는 새 아파트(준공 = 공시 해 또는 그 전해, 수도권 약 120곳): 계획 탭에서 '새 아파트 · 공시 파일에 없음'으로
out['v2_gongsi']['_new'] = [r['apt_seq'] for r in select(db, f"SELECT apt_seq FROM complexes c WHERE build_year >= {int(out['v2_gongsi']['_y'] or 0) - 1} "
                            "AND NOT EXISTS (SELECT 1 FROM complex_gongsi g WHERE g.apt_seq = c.apt_seq) ORDER BY apt_seq")]
out['v2_elemz'] = {r['apt_seq']: _eix[r['sid']] for r in select(db, "SELECT apt_seq, elem_assigned->0->>'id' sid FROM complexes WHERE elem_assigned IS NOT NULL")
                   if r['sid'] in _eix and r['apt_seq'] in _open}
# 단지 → 학교군 안 가장 가까운 중학교(complexes.mid_near 첫째)의 v2_poi.mid 순번. 서울 등은 학교군 안 추첨이라 '배정'이 아니라 '가까운'
_mix = {r['school_id']: i for i, r in enumerate(select(db, "SELECT school_id FROM mid_school WHERE lat IS NOT NULL ORDER BY school_id"))}
out['v2_midz'] = {r['apt_seq']: _mix[r['sid']] for r in select(db, "SELECT apt_seq, mid_near->0->>'id' sid FROM complexes WHERE mid_near IS NOT NULL")
                  if r['sid'] in _mix and r['apt_seq'] in _open}
# 주별 기준 시세(상세 탭 호가 그래프, 2026-10-27 사용자 요청): 호가를 저장한 단지만(user_state v2-naver), 최근 26주 월요일마다 그 주 끝(일요일) 시점의
# A1 규칙 = 최근 60일 중개·비해제·1층 제외 중앙값, 3건 미만이면 90→180일. v2_refw = {단지: {평형: [26주 값(만원) 또는 null]}}, 첫 주 = v2_refw_w0
_nv = select(db, "SELECT v FROM user_state WHERE k = 'v2-naver'")
_nv = (json.loads(_nv[0]['v']) if _nv and isinstance(_nv[0]['v'], str) else (_nv[0]['v'] if _nv else None)) or {}
out['v2_refw'], out['v2_refw_w0'] = {}, None
if _nv:
    _ins = ", ".join("'" + k.replace("'", "''") + "'" for k in _nv)
    for r in select(db, f"""WITH w AS (SELECT generate_series(date_trunc('week', (now() AT TIME ZONE 'Asia/Seoul')::date) - interval '25 weeks',
        date_trunc('week', (now() AT TIME ZONE 'Asia/Seoul')::date), interval '1 week')::date AS wk),
      d AS (SELECT apt_seq, area_group, contract_date cd, price_10k p FROM deals WHERE apt_seq IN ({_ins}) AND NOT is_cancelled AND deal_type = '중개'
        AND floor IS DISTINCT FROM 1 AND contract_date > (now() AT TIME ZONE 'Asia/Seoul')::date - 370),
      x AS (SELECT d.apt_seq, d.area_group ag, w.wk,
        count(*) FILTER (WHERE d.cd > w.wk + 6 - 60) n60, percentile_cont(0.5) WITHIN GROUP (ORDER BY d.p) FILTER (WHERE d.cd > w.wk + 6 - 60) m60,
        count(*) FILTER (WHERE d.cd > w.wk + 6 - 90) n90, percentile_cont(0.5) WITHIN GROUP (ORDER BY d.p) FILTER (WHERE d.cd > w.wk + 6 - 90) m90,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY d.p) m180
        FROM w JOIN d ON d.cd > w.wk + 6 - 180 AND d.cd <= w.wk + 6 GROUP BY 1, 2, 3)
      SELECT apt_seq s, ag, wk::text wk, round(CASE WHEN n60 >= 3 THEN m60 WHEN n90 >= 3 THEN m90 ELSE m180 END)::int v FROM x ORDER BY 1, 2, 3"""):
        out['v2_refw'].setdefault(r['s'], {}).setdefault(str(r['ag']), {})[r['wk']] = r['v']
    _w0 = select(db, "SELECT (date_trunc('week', (now() AT TIME ZONE 'Asia/Seoul')::date) - interval '25 weeks')::date::text w0")[0]['w0']
    out['v2_refw_w0'] = _w0
    from datetime import date as _date, timedelta as _td
    _ws = [(_date.fromisoformat(_w0) + _td(weeks=i)).isoformat() for i in range(26)]
    out['v2_refw'] = {s: {ag: [m.get(w) for w in _ws] for ag, m in g.items()} for s, g in out['v2_refw'].items()}
# 6개월 안 같은 생활권 입주(한국부동산원 입주예정물량 ipju_plan, 📖 입주장 → 전세 하락 p.153~154). 6개월은 🔧
# v2_ipz = {생활권: [[단지, 세대, 'YYYYMM'], ...]}, v2_lz = {단지: 생활권} (입주가 있는 생활권의 상세를 열 수 있는 단지만)
out['v2_ipz'] = {}
for r in select(db, """SELECT lifezone_id z, name, households h, move_in_ym ym FROM ipju_plan WHERE lifezone_id IS NOT NULL
   AND move_in_ym BETWEEN to_char(now() AT TIME ZONE 'Asia/Seoul', 'YYYYMM') AND to_char((now() AT TIME ZONE 'Asia/Seoul') + interval '5 months', 'YYYYMM')
   ORDER BY move_in_ym, households DESC"""):
    out['v2_ipz'].setdefault(r['z'], []).append([r['name'], r['h'], r['ym']])
out['v2_lz'] = {r['apt_seq']: r['z'] for r in select(db, "SELECT apt_seq, lifezone_id z FROM complexes WHERE lifezone_id IS NOT NULL")
                if r['z'] in out['v2_ipz'] and r['apt_seq'] in _open}
# 입주·이주 물량(S7 송희구 2026-12-20: 입주만 보지 말고 멸실·이주도 내 생활권 안에서). 입주 = 앞으로 24개월(ipju_plan).
# 이주 = 기존 세대수. 0 이주 중: 이주 시작 12개월 안 🔧 / 1 곧: 관리처분 인가 24개월 안·이주 전(서울 2021~2025 인가 59곳 중 52곳이 2년 안에 이주 시작)
# / 2 그다음: 사업시행 인가. 도시정비형(상가·업무)과 50세대 미만은 뺌. 경기는 이주 시작일 자료가 없어 이미 이주한 곳이 섞일 수 있음
out['v2_mv'] = {
    'in': [[r['rc'], r['z'], r['name'], int(r['h'] or 0), r['ym'], r['kind']] for r in select(db, """SELECT region_code rc, lifezone_id z, name, households h, move_in_ym ym, kind
      FROM ipju_plan WHERE region_code IS NOT NULL AND move_in_ym BETWEEN to_char(now() AT TIME ZONE 'Asia/Seoul', 'YYYYMM')
       AND to_char((now() AT TIME ZONE 'Asia/Seoul') + interval '23 months', 'YYYYMM') ORDER BY move_in_ym, households DESC""")],
    'out': [[r['rc'], r['nm'], int(r['h']), int(r['k']), r['d'], r['lat'], r['lng']] for r in select(db, """SELECT * FROM (
      SELECT region_code rc, zone_nm nm, existing_hh h, lat::float lat, lng::float lng,
        CASE WHEN stage_no = 6 AND migration_ymd >= current_date - interval '12 months' THEN 0
             WHEN stage_no = 6 AND migration_ymd IS NULL AND mgmt_ymd >= current_date - interval '24 months' THEN 1
             WHEN stage_no = 5 THEN 2 END k,
        to_char(CASE WHEN stage_no = 5 THEN impl_ymd ELSE coalesce(migration_ymd, mgmt_ymd) END, 'YYYYMM') d
      FROM redev_zone WHERE src IN ('seoul', 'gg') AND region_code IS NOT NULL AND existing_hh >= 50 AND coalesce(biz_type, '') NOT LIKE '도시정비형%') t
      WHERE k IS NOT NULL ORDER BY k, d DESC NULLS LAST, h DESC""")]}
# since = 지금 단계에 들어간 날(단계별 날짜 열). old_built = 기존 주택 준공연도(경기만)
out['v2_redev'] = select(db, """SELECT src, region_code rc, umd_name umd, zone_nm, biz_type, stage, stage_no, old_built, lat::float lat, lng::float lng,
  (CASE stage_no WHEN 1 THEN zone_ymd WHEN 2 THEN committee_ymd WHEN 3 THEN assoc_ymd WHEN 4 THEN assoc_ymd WHEN 5 THEN impl_ymd
     WHEN 6 THEN mgmt_ymd WHEN 7 THEN construction_ymd END)::text since
  FROM redev_zone WHERE region_code IS NOT NULL AND coalesce(stage_no, 0) < 8""")
# D8 시간 위험: 서울 정비사업 단계 사이 걸린 해(다음 단계에 간 구역만 → 실제보다 짧게 나옴). rd = 재개발 여부
_seg = {"zc": ("zone_ymd", "assoc_ymd"), "cc": ("committee_ymd", "assoc_ymd"), "ci": ("assoc_ymd", "impl_ymd"),
        "im": ("impl_ymd", "mgmt_ymd"), "mk": ("mgmt_ymd", "construction_ymd")}
out['v2_rdur'] = [r | {"seg": k} for k, (a, b) in _seg.items() for r in select(db, f"""SELECT biz_type LIKE '%재개발%' rd, count(*) n,
  round((percentile_cont(0.5) WITHIN GROUP (ORDER BY ({b} - {a}) / 365.0))::numeric, 1) med,
  round((percentile_cont(0.25) WITHIN GROUP (ORDER BY ({b} - {a}) / 365.0))::numeric, 1) p25,
  round((percentile_cont(0.75) WITHIN GROUP (ORDER BY ({b} - {a}) / 365.0))::numeric, 1) p75
  FROM redev_zone WHERE src = 'seoul' AND {a} IS NOT NULL AND {b} > {a} GROUP BY 1""")]
out['v2_e6t'] = [[r['apt_seq'], r['target_seq'], float(r['ratio_now']), float(r['gap_pct']), r['dist_m'], r['tname']] for r in select(db,
  "SELECT e.apt_seq, e.target_seq, e.ratio_now, e.gap_pct, e.dist_m, c.apt_name tname FROM e6_targets e JOIN complexes c ON c.apt_seq = e.target_seq ORDER BY e.apt_seq, e.rank")]
out['v2_drive'] = {}
for r in select(db, "SELECT apt_seq, dest, minutes FROM complex_drive WHERE minutes IS NOT NULL"):
    out['v2_drive'].setdefault(r['apt_seq'], {})[r['dest']] = float(r['minutes'])
# H3 학원가(입지 사실표, 2026-11-10 사용자 요청): 법정동별 입시·보습 학원+교습소 수(complexes.academy_exam)와 수도권 동 순위. {시군구|동: [수, 순위]}, n = 동 수
_ac = select(db, """WITH a AS (SELECT region_code, umd_name, max(academy_exam) ac FROM complexes WHERE academy_exam IS NOT NULL GROUP BY 1, 2)
 SELECT region_code rc, umd_name umd, ac, rank() OVER (ORDER BY ac DESC) rk, count(*) OVER () n FROM a""")
out['v2_acad'] = {'n': int(_ac[0]['n']) if _ac else 0, 'd': {f"{r['rc']}|{r['umd']}": [int(r['ac']), int(r['rk'])] for r in _ac}}
# 신도시 일정 교차 확인(collector/newtowns.py, 2026-11-10): 청약홈 입주자모집공고 입주 예정 월 [첫, 마지막, 공고 수, 세대 합]
from collector.newtowns import presale_sql as _nt_sql, presale_rows as _nt_rows
out['v2_newtown_ps'] = _nt_rows(select(db, _nt_sql())) if _nt_sql() else {}
# 재건축·리모델링 진행 단계(collector/remodel.py 손 관리 + remodel_auto 자동, 2026-11-15 사용자 요청). 관심·내 단지 + 손 관리 단지.
# {단지: {k: 종류, s: [[단계, 날짜, 설명, 출처 이름, 출처 주소, 자동]], n: 다음, by: 준공 연도}} · 기록 없고 2010년 이전 준공이면 {none: 1, by}
from collector import remodel as _RM
from collector.complex_news import press_name as _pn
import json as _json
_st = {r['k']: r['v'] for r in select(db, "SELECT k, v FROM user_state WHERE k IN ('v2-watch2', 'v2-my2')")}
_jv = lambda v: _json.loads(v) if isinstance(v, str) else v
_ws = [x for x in [*(_jv(_st.get('v2-watch2')) or []), _jv(_st.get('v2-my2'))] if isinstance(x, str) and x]
_rs = sorted(set(_ws) | set(_RM.REMODELS))
_by = {r['apt_seq']: r['build_year'] for r in select(db, "SELECT apt_seq, build_year FROM complexes WHERE apt_seq IN (" + ",".join("'%s'" % x.replace("'", "") for x in _rs) + ")")} if _rs else {}
try:
    _au = select(db, "SELECT apt_seq, stage, first_date::text d, n_press, urls FROM remodel_auto WHERE status = 'auto'")
except Exception as e:   # 0086 전
    print('  remodel_auto 없음:', e); _au = []
# 관심 단지가 정비구역 안이면 그 구역(단계 높은 것 하나)
from collector.redev import STAGE_ORDER as _ZST
_ZN = {'구역지정': '정비구역 지정', '추진위': '추진위원회 승인', '조합설립': '조합설립인가', '사업시행': '사업시행인가', '관리처분': '관리처분인가', '착공': '착공'}
_ZD = (('구역지정', 'zone_ymd'), ('추진위', 'committee_ymd'), ('조합설립', 'assoc_ymd'), ('사업시행', 'impl_ymd'), ('관리처분', 'mgmt_ymd'), ('착공', 'construction_ymd'))
_zn = {}
if _rs:
    for r in select(db, "SELECT DISTINCT ON (r.apt_seq) r.apt_seq, z.zone_nm, z.biz_type, z.stage, z.stage_no, z.src, z.zone_ymd::text, z.committee_ymd::text, "
                        "z.assoc_ymd::text, z.impl_ymd::text, z.mgmt_ymd::text, z.construction_ymd::text FROM complex_redev r JOIN redev_zone z USING (code) "
                        "WHERE r.apt_seq IN (" + ",".join("'%s'" % x.replace("'", "") for x in _rs) + ") ORDER BY r.apt_seq, z.stage_no DESC NULLS LAST"):
        _zn[r['apt_seq']] = r
out['v2_remodel'] = {}
for _s in _rs:
    _m = _RM.REMODELS.get(_s)
    steps = [[x.stage, x.d, x.note, _pn(x.sources[0]) + (f' 외 {len(x.sources) - 1}곳' if len(x.sources) > 1 else ''), x.sources[0], False] for x in (_m.steps if _m else ())]
    for a in _au:
        if a['apt_seq'] == _s:
            u = _jv(a['urls']) or []
            steps.append([a['stage'], a['d'], a['stage'] + ' (기사 제목 기준)', f"기사 {a['n_press']}곳", u[0] if u else '', True])
    steps.sort(key=lambda x: _RM.idx(x[0]))
    z = _zn.get(_s)
    if steps:
        out['v2_remodel'][_s] = {'k': _m.kind if _m else '리모델링', 's': steps, 'n': _m.next if _m else '', 'by': _by.get(_s)}
    elif z:   # 재건축·재개발: 서울 정비사업 현황·경기 정비사업(jobs/redev.py) 공식 단계, 날짜 있는 단계만 줄로
        st = list(_ZST) if (z['stage_no'] or 0) > 0 else ['예정구역', *_ZST]
        now = (z['stage_no'] or 0) - 1 if (z['stage_no'] or 0) > 0 else 0
        lab = '서울시 정비사업 현황' if z['src'] == 'seoul' else '경기 정비사업 현황'
        rows = [[st_, z[c][:10], _ZN.get(st_, st_), lab, '', 'o'] for st_, c in _ZD if z.get(c)]
        rows.sort(key=lambda x: st.index(x[0]))
        if not rows or rows[-1][0] != st[now]:
            rows.append([st[now], '', st[now] + ' (날짜 없음)', lab, '', 'o'])
        out['v2_remodel'][_s] = {'k': z['biz_type'].replace('공동주택', '').replace('아파트지구', ''), 'zone': z['zone_nm'], 'st': st, 's': rows, 'n': '', 'by': _by.get(_s)}
    elif _by.get(_s) and int(_by[_s]) <= _RM.OLD_YEAR:
        out['v2_remodel'][_s] = {'none': 1, 'by': _by[_s], 'chk': str(_RM.CHECKED_NONE[_s]) if _s in _RM.CHECKED_NONE else None}
# 한강뷰 손 관리(collector/hanview.py B안): {단지: [전 세대|일부 동|없음, 설명, 출처 이름, 출처 주소, 확인일]}
from collector.hanview import HANVIEW as _HV
out['v2_hanview'] = {k: [v.kind, v.note, _pn(v.sources[0]) if v.sources[0].startswith('http') else v.sources[0], v.sources[0] if v.sources[0].startswith('http') else '', str(v.checked)]
                     for k, v in _HV.items()}
out['v2_proj'] = select(db, "SELECT name, status, status_date::text, outlook, cbd, region_codes, stations, new_stations FROM transit_projects")
from collector.projects import PROJECTS as _PJ
_rt = {p.name: p.route for p in _PJ}
for _p in out['v2_proj']: _p['route'] = _rt.get(_p['name']) or []   # 역 순서(지도 선 긋기용)
# 아파트위키 링크(jobs/aptwiki.py → apt_wiki, 2026-12-06 사용자). {단지: 위키 문서 이름} · 링크만, 본문 안 가져옴
try:
    out['v2_wiki'] = {r['apt_seq']: r['title'] for r in select(db, "SELECT apt_seq, title FROM apt_wiki")}
except Exception as e:   # 0092 전
    print('  apt_wiki 없음:', e); out['v2_wiki'] = {}
out['seqs'] = SEQS
out['regions'] = {k: v for k, v in REGIONS.items()}
json.dump(out, open(OUT / 'raw.json', 'w'), ensure_ascii=False, default=str)
print({k: len(v) for k, v in out.items()})
