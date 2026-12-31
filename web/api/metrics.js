// 상세 탭 '작가 기준 점검'(2026-11-21). HC_KEY 를 아는 요청만, 단지 하나씩(관심 단지 목록을 공개 data.json 에 싣지 않으려고).
// complex_metrics 의 B2 전고점·저점, B6 상대강도, E2 주변 시세 위치, E3 바로 위 급지(첫 단지 이름), C6 거래 적은 이유
// + C12 3년 비교(2026-11-28): chg_36m·region_chg_36m, 같은 생활권·같은 면적군 이웃 표 nb3 [이름, 3년 전, 지금, 이 단지 여부], 기간 w3
// + 라이벌 격차(2026-12-02 사용자, 리치고 '라이벌 레이스' 참고): 같은 생활권·같은 시군구·같은 면적군, 기준 시세 차이가 비싼 쪽의 7% 안, 500세대+ 단지 최대 3곳.
//   (2026-12-31 비싼 쪽으로 나눔: 전엔 이 단지 값으로 나눠 A의 라이벌은 B 인데 B에는 A가 없는 일이 있었음)
//   라이벌이 없으면 3km 안에서 값이 가장 가까운(20% 안) 단지 2곳을 대신 보여주고 rvw = 1 로 알림. 기준 시세가 없으면(최근 거래 적음) 6개월 값으로 고름 🔧
//   반기(1~6월·7~12월) 중개·비해제·1층 제외 거래 중앙값(반기마다 두 단지 각 2건+)으로 격차 = 이 단지 ÷ 라이벌 − 1.
//   평소 = 마지막 반기를 뺀 반기들 격차의 중앙값, 지금 = 마지막 반기. rv = [[이름, 평소 %, 지금 %, 반기 'YYYYH1', 라이벌 건수, 이 단지 건수, 단지]] 🔧
const { Client } = require('pg');

const RV_BAND = 0.07, RV_HH = 500, RV_MAX = 3, RV_MIN_N = 2, RW_BAND = 0.2, RW_KM = 3, RW_MAX = 2;
const med = (a) => { const v = [...a].sort((x, y) => x - y), h = v.length >> 1; return v.length % 2 ? v[h] : (v[h - 1] + v[h]) / 2; };
// H = {단지: {반기: [중앙값, 건수]}} → 라이벌 줄. 반기가 2개 이상 겹쳐야 함
function rivalRows(H, me, rivals) {
  const mine = H[me] || {}, out = [];
  for (const [seq, name] of rivals) {
    const th = H[seq] || {}, hs = Object.keys(mine).filter(h => th[h] && mine[h][1] >= RV_MIN_N && th[h][1] >= RV_MIN_N).sort();
    if (hs.length < 2) continue;
    const gap = (h) => (mine[h][0] / th[h][0] - 1) * 100, last = hs[hs.length - 1];
    out.push([name, Math.round(med(hs.slice(0, -1).map(gap)) * 10) / 10, Math.round(gap(last) * 10) / 10, last, th[last][1], mine[last][1], seq]);
  }
  return out;
}

const NB_MAX = 12;   // 이웃 표 최대 줄 수(이 단지 포함). 생활권이 넓으면 지금 시세가 가까운 순

module.exports = async (req, res) => {
  if (!process.env.HC_KEY || req.headers['x-hc-key'] !== process.env.HC_KEY) return res.status(401).json({ error: 'key' });
  const s = String((req.query && req.query.s) || '');
  if (!/^\d{5}-\d{1,8}$/.test(s)) return res.status(400).json({ error: 's' });
  const db = new Client({ connectionString: process.env.DATABASE_URL, ssl: { rejectUnauthorized: false } });
  try {
    await db.connect();
    const r = await db.query(`SELECT m.area_group, m.peak_10k, m.peak_month, m.trough_10k, m.trough_month, m.chg_12m, m.region_chg_12m, m.rel_strength,
        m.e2_ratio, m.e2_n, m.e2_basis, m.e3_target_10k, c3.apt_name AS e3_name, m.turnover_pct, m.c6_band_turn, m.c6_reason,
        m.chg_36m, m.region_chg_36m
      FROM complex_metrics m LEFT JOIN complexes c3 ON c3.apt_seq = split_part(m.e3_seqs, ',', 1)
      WHERE m.apt_seq = $1`, [s]);
    const ags = r.rows.filter(x => x.chg_36m != null).map(x => x.area_group);
    if (ags.length) {
      const nb = await db.query(`SELECT m.area_group, c.apt_name, m.y3_10k, m.m6_10k, m.apt_seq = $1 AS me
        FROM complex_metrics m JOIN complexes c USING (apt_seq)
        WHERE c.lifezone_id = (SELECT lifezone_id FROM complexes WHERE apt_seq = $1) AND m.area_group = ANY($2::int[]) AND m.chg_36m IS NOT NULL`, [s, ags]);
      const w = await db.query(`SELECT min(from_month) AS f, min(to_month) AS t FROM deal_y3`);
      const f = w.rows[0] && w.rows[0].f, t = w.rows[0] && w.rows[0].t;
      const yymm = (ym, k) => { if (!ym) return null; let y = +ym.slice(0, 4), m = +ym.slice(4) + k; while (m > 12) { y++; m -= 12; } return String(y).slice(2) + String(m).padStart(2, '0'); };
      const w3 = f ? [yymm(f, 0), yymm(t, 0), yymm(f, 36), yymm(t, 36)] : null;
      for (const row of r.rows) {
        if (row.chg_36m == null) continue;
        const all = nb.rows.filter(x => x.area_group === row.area_group), me = all.find(x => x.me);
        const ref = me ? me.m6_10k : 0;
        const pick = all.sort((a, b) => Math.abs(a.m6_10k - ref) - Math.abs(b.m6_10k - ref)).slice(0, NB_MAX);
        if (me && !pick.includes(me)) pick[pick.length - 1] = me;
        row.nb3 = pick.sort((a, b) => b.m6_10k - a.m6_10k).map(x => [x.apt_name, x.y3_10k, x.m6_10k, x.me ? 1 : 0]);
        row.w3 = w3;
      }
    }
    const ags2 = r.rows.map(x => x.area_group);
    if (ags2.length) {   // 라이벌 격차
      const cand = await db.query(`WITH me AS (SELECT lifezone_id lz, region_code rc, lat, lng FROM complexes WHERE apt_seq = $1),
          base AS (SELECT area_group, coalesce(ref_10k, m6_10k) AS p FROM complex_metrics WHERE apt_seq = $1 AND coalesce(ref_10k, m6_10k) IS NOT NULL AND area_group = ANY($2::int[]))
        SELECT * FROM (SELECT m.apt_seq, c.apt_name, m.area_group, abs(coalesce(m.ref_10k, m.m6_10k) - b.p)::float / greatest(coalesce(m.ref_10k, m.m6_10k), b.p) AS d,
          coalesce(c.lifezone_id = me.lz AND c.region_code = me.rc, false) AS zone,
          sqrt(power((c.lat - me.lat) * 111.2, 2) + power((c.lng - me.lng) * 111.2 * cos(radians(me.lat)), 2)) AS km
        FROM complex_metrics m JOIN complexes c USING (apt_seq) JOIN base b ON b.area_group = m.area_group
          LEFT JOIN kapt_complexes k ON k.kapt_code = c.kapt_code CROSS JOIN me
        WHERE m.apt_seq <> $1 AND coalesce(m.ref_10k, m.m6_10k) IS NOT NULL AND coalesce(k.households, 0) >= ${RV_HH}) z
        WHERE (zone AND d <= ${RV_BAND}) OR (km <= ${RW_KM} AND d <= ${RW_BAND}) ORDER BY d`, [s, ags2]);
      const seqs = [s, ...new Set(cand.rows.map(x => x.apt_seq))];
      if (seqs.length > 1) {
        const hv = await db.query(`SELECT apt_seq, area_group, to_char(contract_date, 'YYYY') || CASE WHEN extract(month FROM contract_date) <= 6 THEN 'H1' ELSE 'H2' END AS h,
            percentile_cont(0.5) WITHIN GROUP (ORDER BY price_10k) AS p, count(*)::int AS n
          FROM deals WHERE apt_seq = ANY($1::text[]) AND area_group = ANY($2::int[]) AND deal_type = '중개' AND NOT is_cancelled AND floor IS DISTINCT FROM 1
          GROUP BY 1, 2, 3`, [seqs, ags2]);
        for (const row of r.rows) {
          const H = {};
          for (const x of hv.rows) if (x.area_group === row.area_group) (H[x.apt_seq] = H[x.apt_seq] || {})[x.h] = [+x.p, x.n];
          const C = cand.rows.filter(x => x.area_group === row.area_group), rows = (a) => rivalRows(H, s, a.map(x => [x.apt_seq, x.apt_name]));
          const rv = rows(C.filter(x => x.zone && x.d <= RV_BAND)), rw = rv.length ? [] : rows(C.filter(x => x.km <= RW_KM));
          if (rv.length) row.rv = rv.slice(0, RV_MAX); else if (rw.length) { row.rv = rw.slice(0, RW_MAX); row.rvw = 1; }
        }
      }
    }
    res.setHeader('Cache-Control', 'private, max-age=3600');
    return res.status(200).json({ d: r.rows });
  } catch (e) {
    return res.status(500).json({ error: 'db' });
  } finally {
    await db.end();
  }
};
module.exports.rivalRows = rivalRows;   // 테스트용(tests/test_metrics_api.py)
