"""raw.json → data.json (시안에 넣을 계산 결과). 지표 정의는 docs/insights/indicators.md A1·B1·B2·D1, ARCHITECTURE 4.3."""
import json, statistics as st, sys
from datetime import date, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / 'tools/prototype/out'
d = json.load(open(OUT / 'raw.json'))
TODAY = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
REG = d['regions']

def months(a, b):
    y, m = int(a[:4]), int(a[4:]); out = []
    while (y, m) <= (int(b[:4]), int(b[4:])):
        out.append(f"{y}{m:02d}"); y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out

ALL = months('202001', '202610')
GAP = set()  # 2026-10-12 backfill 로 공백 해소
mon = {r['m']: r for r in d['monthly']}
monthly = [{'m': m, 'n': (mon[m]['n'] if m in mon else None), 'p84': (round(mon[m]['p84']) if m in mon and mon[m]['p84'] else None),
            'gap': m in GAP, 'partial': m in ('202609', '202610')} for m in ALL]
from collector.volume import SHOW_SHARE
for _m in monthly:   # C1: 신고가 덜 들어온 달의 보정 추정 (보인 비율 SHOW_SHARE 이상만 화면에 숫자)
    nc = next((r for r in d.get('nowcast', []) if r['m'] == _m['m']), None)
    if nc and _m['partial']:
        _m['share'] = round(float(nc['share']) * 100)
        if float(nc['share']) >= SHOW_SHARE:
            _m.update(est=nc['est'], lo=nc['lo'], hi=nc['hi'])

def band(price):  # D1 정상 범위 (책 p.152), 사이 가격대는 선형 보간
    pts = [(0, (60, 90)), (50000, (60, 90)), (80000, (50, 60)), (150000, (50, 60)), (200000, (30, 50)), (10**9, (30, 50))]
    for (x0, r0), (x1, r1) in zip(pts, pts[1:]):
        if x0 <= price <= x1:
            t = 0 if x1 == x0 else (price - x0) / (x1 - x0)
            return [round(r0[0] + (r1[0] - r0[0]) * t), round(r0[1] + (r1[1] - r0[1]) * t)]


CANDP = {r['apt_seq'] for r in d.get('cand_proj', [])}
nm6 = {r['apt_seq']: r['apt_name'] for r in d.get('e6_names', [])}
RM = {}
for _r in d.get('region_monthly', []):
    RM.setdefault((_r['series'], _r['region']), []).append((_r['period'], float(_r['value'])))
def reg(rc):
    """같은 시군구 전세가율(최신)과 인구 5년 변화(12월끼리). D1 지역값을 단지값 옆에 (M5), H3 학령인구·D7 생산가능인구."""
    jr = RM.get(('jeonse_ratio', rc), [])
    out = {'jr': jr[-1] if jr else None, 'jr_seoul': (RM.get(('jeonse_ratio', '11')) or [None])[-1]}
    for k in ('school', 'working', 'total'):
        ps = RM.get((f'pop_{k}', rc), [])
        if len(ps) >= 6:
            out[k] = [ps[-6][0], ps[-6][1], ps[-1][0], ps[-1][1]]
    inc = d.get('income', [])
    if inc:
        y1 = max(r['year'] for r in inc)
        last = [r for r in inc if r['year'] == y1]          # 1인당 많은 순
        me = next((r for r in last if rc in (r['region_codes'] or '').split(',')), None)
        old = me and next((r for r in inc if r['year'] != y1 and r['sido'] == me['sido'] and r['name'] == me['name']), None)
        if me:
            out['income'] = [old['year'] if old else None, old['avg_pay_10k'] if old else None, y1, me['avg_pay_10k'],
                             last.index(me) + 1, len(last), f"{me['sido']} {me['name']}"]
    return out
def loc(seq):
    """E8 상급지까지 거리 + H3 학원가 순위."""
    z = next((x for x in d.get('cx_loc', []) if x['apt_seq'] == seq), None)
    return {k: v for k, v in z.items() if k != 'apt_seq'} if z else None
from collector.policy import CALC_EFFECT, EVENTS, regulated_now, toh_now, zones_for


def in_events(kind: str, d: str, near: int = 3) -> bool:
    """뉴스 자동 추가 줄이 손으로 넣은 정책 사건(EVENTS)과 같은 것인지: 같은 종류, 날짜 ±near 일(jobs/policy_news.SAME 과 같은 3일)."""
    x = date.fromisoformat(d[:10])
    return any(k == kind and abs((e - x).days) <= near for e, k, _, _ in EVENTS)
from collector.newtowns import NEWTOWNS
from collector.promises import export as promises_export
from collector.projects import PROJECTS
import calendar
def liq(seq, gr):
    """C3·C4 (complex_liquidity) + 상승기에 걸린 토지거래허가구역 (collector/policy.py)."""
    z = next((x for x in d.get('cx_liq', []) if x['apt_seq'] == seq), None)
    if not z:
        return None
    o = {k: (float(v) if isinstance(v, str) and k not in ('peak_m', 'trough_m', 'window_src') else v) for k, v in z.items() if k != 'apt_seq'}
    y, m = int(o['peak_m'][:4]), int(o['peak_m'][4:])
    zs = zones_for(seq[:5], gr and gr['umd_name'], date(2020, 1, 1), date(y, m, calendar.monthrange(y, m)[1]), kind='토허')
    o['toh'] = [f"{zz.start:%Y.%m}~ {zz.note.split('.')[0]}{' (구역이 동 일부라 이 단지가 들어가는지 확인 필요)' if zz.scope == 'part' else ''}" for zz in zs]
    return o

cx = []
for seq in d['seqs']:
    deals = [r for r in d['cx_deals'] if r['apt_seq'] == seq]
    ok = [r for r in deals if not r['is_cancelled'] and r['deal_type'] == '중개']
    okr = [r for r in ok if r['floor'] != 1]  # 기준 시세용: 1층 제외 (sql/metrics.sql base)
    name = deals[-1]['apt_name']
    bym = {}
    for r in okr: bym.setdefault(r['cd'][:7].replace('-', ''), []).append(r['price_10k'])
    ref = []  # 3개월 이동 중앙값 (B1·B2 의 월별 기준 시세)
    for i, m in enumerate(ALL):
        win = sum((bym.get(x, []) for x in ALL[max(0, i - 2):i + 1]), [])
        ref.append({'m': m, 'v': round(st.median(win)) if win and m not in GAP else None, 'n': len(bym.get(m, []))})
    def rng(a, b, f):
        vs = [x['v'] for x in ref if a <= x['m'] <= b and x['v']]
        return f(vs) if vs else None
    P, T = rng('202101', '202206', max), rng('202207', '202306', min)
    # A1 기준 시세: 최근 60일 중앙값, 3건 미만이면 90→180일
    C = conf = cdays = None
    for days, c in ((60, '높음'), (90, '보통'), (180, '낮음')):
        w = [r['price_10k'] for r in okr if date.fromisoformat(r['cd']) > TODAY - timedelta(days=days)]
        if len(w) >= 3: C, conf, cn, cdays = round(st.median(w)), c, len(w), days; break
    # 자료 충분도 근거 (sql/metrics.sql 2-1): 창 안 가격 범위, 뺀 1층 건수, 마지막 거래일(1층 포함)
    cwin = [r for r in ok if cdays and date.fromisoformat(r['cd']) > TODAY - timedelta(days=cdays)]
    cspread = cdays and {'days': cdays, 'lo': min(r['price_10k'] for r in cwin if r['floor'] != 1),
                         'hi': max(r['price_10k'] for r in cwin if r['floor'] != 1),
                         'f1': sum(r['floor'] == 1 for r in cwin), 'last': max(r['cd'] for r in ok)}
    rec = (C - T) / (P - T) if (C and P and T and P > T) else None
    # B2 회복 패턴은 서버(sql/metrics.sql, 국면 조건 포함) 값을 그대로 쓴다. 위 P·T·rec 는 차트 표시용
    srv = [r for r in d.get('cx_phase', []) if r['apt_seq'] == seq and r['area_group'] in (84, 85) and r.get('pattern')]
    pattern = max(srv, key=lambda r: r['area_group'] == 84)['pattern'] if srv else None
    rents = [r for r in d['cx_rent'] if r['apt_seq'] == seq]
    jm = {}
    for r in rents:
        if r['n_jeonse'] and r['jeonse_median_10k']:
            jm.setdefault(r['m'], []).append((r['n_jeonse'], r['jeonse_median_10k']))
    jser = [{'m': m, 'v': round(sum(n * v for n, v in jm[m]) / sum(n for n, _ in jm[m]))} for m in ALL if m in jm]
    cur = [r for r in rents if r['m'] in ('202609', '202610')]
    new = [(r['n_jeonse_new'], r['jeonse_new_median_10k']) for r in cur if r['n_jeonse_new'] and r['jeonse_new_median_10k']]
    allj = [(r['n_jeonse'], r['jeonse_median_10k']) for r in cur if r['n_jeonse'] and r['jeonse_median_10k']]
    nb = band(C) if C else None
    n12 = sum(1 for r in ok if date.fromisoformat(r['cd']) > TODAY - timedelta(days=365))
    phs = [r for r in d.get('cx_phase', []) if r['apt_seq'] == seq and r['phase']]
    ph = max(phs, key=lambda r: r['area_group'] == 84) if phs else None  # 84 우선
    m84 = [r for r in d.get('cx_phase', []) if r['apt_seq'] == seq and r['area_group'] in (84, 85)]
    m84 = max(m84, key=lambda r: r['area_group'] == 84) if m84 else None
    gr = next((g for g in d.get('cx_grade', []) if g['apt_seq'] == seq), None)
    if m84 and m84.get('jeonse_n'):  # 서버(sql/metrics.sql js)가 원본 계약으로 계산한 실제 중앙값
        J, jn, jsrc, japprox = m84['jeonse_10k'], m84['jeonse_n'], m84['jeonse_src'], False
    else:  # 서버 값이 없으면 월별 중앙값의 건수 가중 평균(근사)
        src = new or allj
        J = round(sum(n * v for n, v in src) / sum(n for n, _ in src)) if src else None
        jn, jsrc, japprox = sum(n for n, _ in src) if src else 0, '신규' if new else '전체', True
    ratio = J / C * 100 if (J and C) else None
    cx.append({'grade': gr and gr['grade'] is not None and {k: gr[k] for k in ('umd_name', 'grade', 'value_10k', 'q1_10k', 'q3_10k', 'n_complex', 'old_share', 'flag_rebuild', 'flag_gap', 'new_big_name', 'new_big_10k', 'asof')},
               'hh': gr and gr['households'],
               'm': m84 and {k: m84.get(k) for k in ('jeonse_24m_10k', 'jeonse_24m_n', 'jeonse_24m_approx', 'reverse_risk', 'jeonse_months', 'jeonse_excl', 'reserve_10k', 'real_ref_10k', 'base2020_10k', 'real_chg_2020',
               'turnover_pct', 'turnover_state', 'e3_target_10k', 'e3_chg_12m', 'rel_strength_e3', 'e2_ratio', 'e2_n', 'e2_basis', 'e4_cap_10k', 'e4_cap_n', 'e4_compress', 'e4_sizes', 'f1_zone_24m', 'f1_sgg_24m', 'f1_ipju', 'f1_next', 'd4_jeonse_chg', 'd4_n', 'd4_cause', 'a5_est_10k', 'a5_from_ag', 'a5_n', 'c6_band_hh', 'c6_band_turn', 'c6_region_med', 'c6_reason')},
               'proj_st': [[z['name'], z['status'], z['st'], int(float(z['m']))] for z in d.get('cx_proj', []) if z['apt_seq'] == seq],
               'acc': next(({k: z[k] for k in ('station_name', 'station_m', 'h2_cbd_min', 'h2_cbd_tr', 'h2_ybd_min', 'h2_ybd_tr', 'h2_gbd_min', 'h2_gbd_tr')} for z in d.get('cx_access', []) if z['apt_seq'] == seq), None),
               'liq': liq(seq, gr),
               'e6t': [[nm6.get(r['target_seq'], r['target_seq']), float(r['ratio_now']), float(r['gap_pct']), r['dist_m']] for r in d.get('e6_targets', []) if r['apt_seq'] == seq][:3],
               'reg': reg(seq[:5]),
               'loc': loc(seq),
               'search': next(({k: v for k, v in z.items() if k != 'apt_seq'} for z in d.get('cx_search', []) if z['apt_seq'] == seq), None),
               'redev': [{k: v for k, v in z.items() if k != 'apt_seq'} for z in d.get('cx_redev', []) if z['apt_seq'] == seq],
               'rph': next(({k: z[k] for k in ('region_name', 'phase', 'chg_12m', 'asof', 'sido_level')} for z in d.get('cx_rphase', []) if z['apt_seq'] == seq), None),
               'bldg': next(({k: v for k, v in z.items() if k != 'apt_seq'} for z in d.get('cx_bldg', []) if z['apt_seq'] == seq), None),
               'zone': next(({k: z[k] for k in ('name', 'e5_ratio', 'e5_n', 'e7_new_ppm', 'e7_mid_ppm', 'e7_old_ppm', 'e7_n', 'f1_react_rel', 'f1_react_n')} for z in d.get('cx_zone', []) if z['apt_seq'] == seq), None),
               'e3': m84 and m84['e3_seqs'] and [n['apt_name'] for n in d.get('e3_names', []) if n['apt_seq'] in m84['e3_seqs'].split(',')],
               'phase': ph and {k: ph[k] for k in ('phase', 'chg_12m', 'up_months', 'down_months', 'last3', 'region_chg_12m', 'rel_strength')}, 'seq': seq, 'name': name, 'region': REG[seq[:5]], 'P': P, 'T': T, 'C': C, 'conf': conf, 'cn': cn if C else 0, 'cs': cspread,
               'rec': rec, 'pattern': pattern, 'J': J, 'jn': jn, 'jsrc': jsrc, 'japprox': japprox, 'ratio': ratio, 'band': nb,
               'n12': n12, 'ref': ref,
               'pts': [[r['cd'], r['price_10k'], r['floor']] for r in ok],
               'jser': jser})

def status(r):
    seoul = r['region_code'].startswith('11')
    if r['is_cancelled']: return 'cancelled'
    if r['deal_type'] != '중개': return 'direct'
    if not seoul: return 'short'          # 경기·인천: 이력이 2026-09부터라 전고점 판정 보류
    if r['prev_high'] is None: return 'first'
    return 'high' if r['price_10k'] > r['prev_high'] else 'below'
today = [{**r, 'region': REG[r['region_code']], 'status': status(r)} for r in d['today']]
rh = d['recent_highs']

# R-ONE 주간: 최신 주 대비 직전 주(주간), 52주 전 이전의 가장 가까운 주(연간). 연속 상승 주수는 서울·수도권 시계열에서.
def week_run(s):
    """주간 지수 s → (같은 방향 연속 주수, 방향 1 상승·-1 하락·0 보합, 그 전 반대 방향 주수).
    2026-12-07: 예전엔 오른 주만 세서 하락 전환 주에 '0주 연속 하락'으로 보였음"""
    sg = lambda i: (s[i] > s[i - 1]) - (s[i] < s[i - 1])
    n, dirn = 0, (sg(len(s) - 1) if len(s) > 1 else 0)
    i = len(s) - 1
    while dirn and i > 0 and sg(i) == dirn: n += 1; i -= 1
    prev = 0
    while dirn and i > 0 and sg(i) == -dirn: prev += 1; i -= 1
    return n, dirn, prev
def weekly():
    rows = d['rone']
    dates = sorted({r['d'] for r in rows})
    if len(dates) < 2:
        return None
    last, prev = dates[-1], dates[-2]
    yd = [x for x in dates if x <= (date.fromisoformat(last) - timedelta(days=364)).isoformat()]
    year = yd[-1] if yd else None
    qd = [x for x in dates if x <= (date.fromisoformat(last) - timedelta(days=91)).isoformat()]
    q13 = qd[-1] if qd else None  # D2: 13주(약 3개월) 전 발표 주
    # 시장 탭 기간별 변동 표(2026-11-12 사용자 요청 시안, Ladderprice 5단계): 4주(1개월)·26주(6개월) 전 발표 주도
    md = [x for x in dates if x <= (date.fromisoformat(last) - timedelta(days=28)).isoformat()]
    m4 = md[-1] if md else None
    hd = [x for x in dates if x <= (date.fromisoformat(last) - timedelta(days=182)).isoformat()]
    h26 = hd[-1] if hd else None
    val = {(r['stat'], r['cls_id'], r['d']): r['value'] for r in rows}
    v = {}
    for r in rows:
        if r['region_code'] and r['d'] == last:
            k = 't' if r['stat'] == 'sale' else 'j'
            a, b = r['value'], val.get((r['stat'], r['cls_id'], prev))
            y = val.get((r['stat'], r['cls_id'], year)) if year else None
            v.setdefault(r['region_code'], {})[k] = round((a / b - 1) * 100, 2) if b else None
            v[r['region_code']]['y' + k] = round((a / y - 1) * 100, 2) if y else None
            q = val.get((r['stat'], r['cls_id'], q13)) if q13 else None
            v[r['region_code']]['q' + k] = round((a / q - 1) * 100, 2) if q else None
            for pre, dd in (('m', m4), ('h', h26)):
                x = val.get((r['stat'], r['cls_id'], dd)) if dd else None
                v[r['region_code']][pre + k] = round((a / x - 1) * 100, 2) if x else None
    agg = {}   # 서울·수도권 전체(시군구 코드 없는 행): 1개월·3개월·6개월·1년
    for cls, nm in ((50008, 'seoul'), (50002, 'sudo')):
        for stat, k in (('sale', 't'), ('jeonse', 'j')):
            a = val.get((stat, cls, last))
            for pre, dd in (('m', m4), ('q', q13), ('h', h26), ('y', year)):
                x = val.get((stat, cls, dd)) if dd and a else None
                agg.setdefault(nm, {})[pre + k] = round((a / x - 1) * 100, 2) if x else None
    tot = {}
    for stat, k in (('sale', 't'), ('jeonse', 'j')):
        for cls, nm in ((50008, 'seoul'), (50002, 'sudo')):
            sr = [x for x in d['rone_series'] if x['stat'] == stat and x['cls_id'] == cls]
            s = [x['value'] for x in sr]
            n, dirn, prev = week_run(s)
            # c12: 최근 12주 주간 변동률(시장 탭 숫자 카드 막대, 2026-11-14 디자인 3-A)
            tot[f'{nm}_{k}'] = {'w': round((s[-1] / s[-2] - 1) * 100, 2), 'streak': n, 'dir': dirn, 'prev': prev, 'weeks': len(s),
                                'c12': [round((s[i] / s[i - 1] - 1) * 100, 3) for i in range(max(1, len(s) - 12), len(s))],
                                'c12d': [sr[i]['d'] for i in range(max(1, len(s) - 12), len(s))]}   # 막대마다 그 주(마우스 올리면 표시, 2026-11-15)
    from collector.regions import REGIONS
    return {'date': last, 'prev_date': prev, 'year_date': year, 'q13_date': q13, 'm4_date': m4, 'h26_date': h26, 'agg': agg, 'v': v, 'tot': tot,
            'nodata': [c for c in REGIONS if c not in v and c != '28720']}

def g1():  # 유동성·소득·집값 2005 = 100 (📖 p.50), collector/market.py rebase
    from collector.market import rebase
    out = {}
    for k in ('m2', 'household_income', 'apt_kb_nat', 'apt_kb_seoul'):
        out[k] = [[p, v] for p, v in rebase([(r['period'], float(r['value'])) for r in d['g1'] if r['series'] == k])]
    return out

def g2():  # 금리와 집값 (📖 p.48~49): 기준금리, 서울 아파트(KB) 전년비, 달마다 동행/역행
    from collector.market import rate_price_relation, yoy_series
    ser = lambda k: [(r['period'], float(r['value'])) for r in d['g1'] if r['series'] == k]
    rate, kb = ser('base_rate'), ser('apt_kb_seoul')
    yy = [p for p in yoy_series(kb) if p[0] >= '200601']
    return {'rate': [[p, v] for p, v in rate if p >= '200601'], 'yoy': [[p, v] for p, v in yy],
            'rel': [[p, x] for p, x in rate_price_relation(rate, kb) if p >= '200601']}

def e6():
    """E6: 최근 끝난 20분기 84㎡ 분기 중앙가. 🔧 12분기 이상 값이 있고 마지막 2분기 중 하나에 값이 있는 단지만."""
    y, q = TODAY.year, (TODAY.month - 1) // 3      # 이번 분기 바로 전(끝난 분기)
    if q == 0:
        y, q = y - 1, 4
    qs = []
    for _ in range(20):
        qs.append(f"{y}Q{q}")
        y, q = (y, q - 1) if q > 1 else (y - 1, 4)
    qs.reverse()
    nm = {r['apt_seq']: r for r in d.get('e6_names', [])}
    rows = []
    for a, v in d.get('e6', {}).items():
        if a not in nm or sum(1 for x in qs if x in v) < 12 or not (qs[-1] in v or qs[-2] in v):
            continue
        r = nm[a]
        rows.append([r['apt_name'], r['region_code'], r['umd_name'], [round(v[x]) if x in v else None for x in qs], a])
    rows.sort(key=lambda r: (r[1], r[0]))
    ix = {r[4]: i for i, r in enumerate(rows)}
    # 서버 목표 후보(jobs/gap.py): {지금 집 순번: [[목표 순번, 배율, 격차 위치 %, 거리 m], ...]} — 두 단지 모두 이 목록에 있을 때만
    t = {}
    for r in d.get('e6_targets', []):
        if r['apt_seq'] in ix and r['target_seq'] in ix:
            t.setdefault(ix[r['apt_seq']], []).append([ix[r['target_seq']], float(r['ratio_now']), float(r['gap_pct']), r['dist_m']])
    # 다섯째 칸(단지 일련번호)은 시안 v2 가 쓴다(build_v2.py). 기존 시안은 앞 네 칸만 읽는다
    return {'q': qs, 'cx': rows, 't': t}

from collector.regions import REGIONS
def with_label_points(geo: dict) -> dict:
    """지도 글씨 위치(lp): 경계에서 가장 먼 안쪽 점. 화면(template_v2.html labelPt)과 같은 계산을 미리 해 둔다(첫 화면 약 0.15초, 2026-10-26)."""
    import math
    import re
    for g in geo.values():
        rings, cur = [], None
        for seg in re.findall(r"[MLZ][^MLZ]*", g["d"]):
            t, n = seg[0], [float(x) for x in re.split(r"[ ,]+", seg[1:].strip()) if x]
            if t == "M":
                cur = []
                rings.append(cur)
            if t != "Z":
                cur.extend((n[i], n[i + 1]) for i in range(0, len(n) - 1, 2))
        pts = [p for r in rings for p in r]
        if not pts:
            continue
        x0, x1, y0, y1 = min(p[0] for p in pts), max(p[0] for p in pts), min(p[1] for p in pts), max(p[1] for p in pts)

        def inside(x, y):
            c = False
            for r in rings:
                j = len(r) - 1
                for i in range(len(r)):
                    (xi, yi), (xj, yj) = r[i], r[j]
                    if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                        c = not c
                    j = i
            return c

        def seg_d(x, y, a, b):
            dx, dy = b[0] - a[0], b[1] - a[1]
            l2 = dx * dx + dy * dy
            t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / l2 if l2 else 0.0))
            return math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)

        def edge(x, y):
            return min(seg_d(x, y, r[j], r[i]) for r in rings for i, j in ((i, i - 1 if i else len(r) - 1) for i in range(len(r))))

        c = g.get("c")
        c = json.loads(c) if isinstance(c, str) else c
        best, bd, N = c, (edge(*c) if c and inside(*c) else -1), 22
        for i in range(1, N):
            for j in range(1, N):
                x, y = x0 + (x1 - x0) * i / N, y0 + (y1 - y0) * j / N
                if not inside(x, y):
                    continue
                cx, cy = c or (x, y)
                d = edge(x, y) - 0.15 * math.hypot(x - cx, y - cy) * 0.1
                if d > bd:
                    bd, best = d, [x, y]
        if best:
            g["lp"] = [round(best[0], 1), round(best[1], 1)]
    return geo


json.dump({'monthly': monthly, 'cx': cx, 'today': today,
           'recent': {'n': len(rh), 'highs': sum(r['price_10k'] > r['prev_high'] for r in rh)},
           'weekly': weekly(), 'signals': {r['key']: r for r in d['signals']},
           'macro': {k: [[r['period'], float(r['value'])] for r in d['macro'] if r['series'] == k] for k in {r['series'] for r in d['macro']}},
           'g1': g1(), 'g2': g2(), 'e6': e6(),
           'unsold': [{k: (float(r[k]) if isinstance(r[k], str) and k in ('r', 'rn') else r[k]) for k in r} for r in d.get('unsold', [])],
           'policy': [[r['d'], r['kind'], r['title']] for r in d.get('policy_events', [])]
                     + [[r['d'], r['kind'], r['title'], 'ok' if r['ok'] in (True, 't', 'true', 1) else 'auto'] for r in d.get('policy_auto', [])
                        if not in_events(r['kind'], r['d'])],   # 자동 추가(0082). 2026-12-12: policy.py 에 넣은 사건과 같은 것(±3일)은 한 번만
           'calc_fx': {f"{k[0].isoformat()}|{k[1]}": v[0] for k, v in CALC_EFFECT.items()},   # 계산기 영향(collector/policy.py)
           'sentiment': {k: v for (sr, k), v in RM.items() if sr == 'sentiment'},
           'reg_now': regulated_now(TODAY), 'v2_toh': toh_now(TODAY),
           # H4 호재 단계 [이름, 단계, 단계 날짜, 전망, 업무지구, 시군구들, 출처] (collector/projects.py)
           'projects': [[p.name, p.status, p.status_date and p.status_date.isoformat(), p.outlook, list(p.cbd), list(p.region_codes), p.source] for p in PROJECTS],
           # 풍선효과: 사건별 [시군구, 그룹, 13주, 26주, 주 수, 지금까지, 외지인 전, 후, 서울 전, 후] / 그룹 중앙값 경로 [그룹, 주, 중앙값, n]
           'balloon': {e: {'rows': [[r['rc'], r['grp'], *[r[k] and float(r[k]) for k in ('chg_13w', 'chg_26w')], r['weeks_now'],
                                     *[r[k] and float(r[k]) for k in ('chg_now', 'ob', 'oa', 'sb', 'sa')]] for r in d.get('balloon', []) if r['e'] == e],
                           'path': [[r['grp'], r['week'], float(r['m']), r['n']] for r in d.get('balloon_path', []) if r['e'] == e]}
                       for e in sorted({r['e'] for r in d.get('balloon', [])})},
           'auction': {a: [[r['period_month'].replace('-', ''), float(r['sale_ratio']) * 100] for r in d.get('auction', []) if r['area_code'] == a]
                       for a in ('서울', '경기', '인천', '전국')},
           # ⑦ 후보 단지: [단지, 시군구, 동, 면적군, 기준 시세(만원), 신뢰도, 국면, 급지, 재건축 기대, 동 안 격차, 신축 대단지, 세대수, 준공, 월 회전율 %, 하락기 거래 시군구 안 분위(C3), 추정가(A5) 여부, 착공·확정 철도 역 700m 안(H4), 용적률, 세대당 대지㎡, 정비 단계, 단계 번호, 일반분양 백분위(H5), …, 용도지역(28)]
           'cand': [[r['apt_name'], r['region_code'], r['umd_name'], r['area_group'], r['ref_10k'], r['confidence'], r['phase'], r['grade'],
                     bool(r['flag_rebuild']), bool(r['flag_gap']), r['new_big_name'] == r['apt_name'] if r['new_big_name'] else False,
                     r['households'], r['build_year'], r['turnover_pct'] and float(r['turnover_pct']),
                     r.get('down_rank') and float(r['down_rank']), ((r.get('a5_from_ag') or True) if r.get('est') else False), r['apt_seq'] in CANDP,
                     r.get('vl_rat') and float(r['vl_rat']), r.get('land_per_hh') and float(r['land_per_hh']), r.get('stage'), r.get('stage_no'),
                     r.get('gen_pct') and float(r['gen_pct']), r.get('zsrc'), r['apt_seq'],
                     r.get('jeonse_10k'), r.get('jeonse_n'), r.get('reverse_risk'), r.get('jeonse_24m_10k'), r.get('use_zone'),
                     # B2 회복 패턴 1 신고가 돌파·2 순조로운 회복·3 회복 지연, +4 = C7 2023년 초 대비 반등 없음(2026-11-21 찾기 필터·상세 점검)
                     {'신고가 돌파': 1, '순조로운 회복': 2, '회복 지연': 3}.get(r.get('pattern'), 0) + (4 if r.get('no_rebound') else 0)]
                    # [30] 새 전세 계약 몇 달치(없으면 갱신 포함), [31] 공공임대로 추정해 뺀 수. 있을 때만 붙인다
                    + ([r.get('jeonse_months') or 0, r['jeonse_excl']] if r.get('jeonse_excl') else [r['jeonse_months']] if r.get('jeonse_months') else []) for r in d.get('cand', [])],
           **{k: v for k, v in d.items() if k.startswith('v2_')},   # 시안 v2 전용(extract.py 'v2_' 키를 그대로)
           'price_bands': d.get('price_bands', []),
           'b2_validation': d.get('b2_validation', []),
           'geo': with_label_points(json.load(open(ROOT / 'data/geo/sudogwon_sgg_20260701.json'))),
           'han': json.load(open(ROOT / 'data/geo/han_river_2025.json'))['d'],   # 한강 선(tools/prototype/han_river.py)
           # 신도시·신규택지(collector/newtowns.py, 손 관리): [이름, 시군구 코드들, 호수, 단계, 일정, 묶음, 호수 발표 연도]. 공고 일정은 v2_newtown_ps
           'v2_newtown': [[t.name, list(t.region_codes), t.homes, t.stage, t.plan, t.group, t.year] for t in NEWTOWNS],
           # 공급 약속 이행(collector/promises.py): t = 올해 수도권 착공 [연도, 목표, 전망, 마지막 달, 합], p = 약속별 단계
           'v2_prom': promises_export([(r['period'], r['value']) for r in d['macro'] if r['series'] == 'starts_sudo_all']),
           'region_names': REGIONS, 'asof': TODAY.isoformat()}, open(OUT / 'data.json', 'w'), ensure_ascii=False)
for c in cx: print(c['name'], c['region'], c['P'], c['T'], c['C'], c['conf'], c['cn'], c['pattern'], c['rec'] and round(c['rec'],2), c['J'], c['jn'], c['ratio'] and round(c['ratio']), c['band'], c['n12'])
print('today statuses', {s: sum(t['status'] == s for t in today) for s in set(t['status'] for t in today)})
