// 상세 탭 최근 실거래 6개월 보기·호가 그래프 실거래 ◆ (2026-10-28 사용자 요청). HC_KEY 를 아는 요청만, 단지 하나씩.
// data.json 에 6개월치를 넣으면 모든 단지면 너무 크고, 관심 단지만 넣으면 공개 파일에 관심 단지 목록이 드러나서 여기서 준다.
// 기준 시세 주별 계산(60일 → 90 → 180일)에 쓰도록 6개월 + 180일. 2026-11-21: 관심 탭 '시세 흐름 겹쳐 보기'(2년 + 3개월 창)로 760일, 등기 여부 추가. [계약일 YYMMDD, 평형, 층, 가격(만원), 직거래 1/0]
const { Client } = require('pg');

// 관심 탭 '하락'(2026-12-30 사용자): 이번 고점에서 얼마나 내렸나. 고점 = 2025년부터 실거래 3건 가운데 값의 최고, 지금 = 마지막 3건의 가운데 값.
// 1층·직거래·앞 1년 가운데 값의 65% 미만은 뺌, 3건이 240일 안에 있을 때만 🔧. 2년(760일)이 지나 고점이 창 밖으로 나가도 남도록 서버에서 셈한다.
// 지난 하락장 = complex_metrics 전고점 → 저점(%). 돌려줌: {평형: [고점(만), 고점 월 YYMM, 지금(만), 최근 180일 건수, 지난 하락장 %]}
const CY_FROM = '2025-01-01';
const day = (d) => Date.UTC(2000 + +d.slice(0, 2), +d.slice(2, 4) - 1, +d.slice(4)) / 864e5;
const mid = (a) => { const v = [...a].sort((x, y) => x - y), h = v.length >> 1; return v.length % 2 ? v[h] : (v[h - 1] + v[h]) / 2; };
function cycle(rows, past, today) {   // rows = [YYMMDD, 평형, 층, 가격, 직거래], past = {평형: %}
  const A = rows.filter(x => !x[4] && x[2] > 1).map(x => [day(x[0]), x[1], x[3], x[0]]).sort((x, y) => x[0] - y[0]), out = {};
  const near = (o, ag) => { const k = Object.keys(o).map(Number).filter(z => Math.abs(z - ag) <= 2).sort((x, y) => Math.abs(x - ag) - Math.abs(y - ag))[0]; return k == null ? null : o[k]; };
  for (const ag of new Set([...A.map(x => x[1]), ...Object.keys(past).map(Number)])) {
    const L0 = A.filter(x => Math.abs(x[1] - ag) <= 3), L = L0.filter((x, i) => { const y = L0.slice(0, i).filter(z => z[0] >= x[0] - 365).map(z => z[2]); return y.length < 2 || x[2] >= mid(y) * 0.65; });
    let pk = null, now = null;
    for (let i = 2; i < L.length; i++) if (L[i][0] - L[i - 2][0] <= 240) { const m = mid([L[i - 2][2], L[i - 1][2], L[i][2]]); now = m; if (!pk || m > pk[0]) pk = [m, L[i][3].slice(0, 4)]; }
    const o = near(past, ag);
    if (pk || o != null) out[ag] = [pk && pk[0], pk && pk[1], now, L.filter(x => x[0] >= today - 180).length, o];
  }
  return out;
}

module.exports = async (req, res) => {
  if (!process.env.HC_KEY || req.headers['x-hc-key'] !== process.env.HC_KEY) return res.status(401).json({ error: 'key' });
  // 2026-12-28: 화면을 열 때 단지마다 따로 부르면 DB 접속 수를 넘겨 일부가 실패 → ss=단지,단지,…(최대 40곳)로 한 번에. s=단지 하나는 옛 화면용
  const q = req.query || {}, many = !!q.ss, L = String(q.ss || q.s || '').split(','), s = many ? L : L.slice(0, 1);
  if (!s.length || L.length > (many ? 40 : 1) || !s.every(x => /^\d{5}-\d{1,8}$/.test(x))) return res.status(400).json({ error: 's' });
  const db = new Client({ connectionString: process.env.DATABASE_URL, ssl: { rejectUnauthorized: false } });
  try {
    await db.connect();
    const r = await db.query(`SELECT to_char(contract_date, 'YYMMDD') d, area_group ag, floor fl, price_10k p, CASE WHEN deal_type = '직거래' THEN 1 ELSE 0 END dt,
        CASE WHEN rgst_date IS NOT NULL THEN 1 ELSE 0 END rg, apt_dong dg, apt_seq s,
        contract_date >= (now() AT TIME ZONE 'Asia/Seoul')::date - 760 AS w
      FROM deals WHERE apt_seq = ANY($1::text[]) AND NOT is_cancelled AND contract_date >= LEAST((now() AT TIME ZONE 'Asia/Seoul')::date - 760, '${CY_FROM}'::date)
      AND area_group BETWEEN 40 AND 135 ORDER BY contract_date DESC`, [s]);
    // 2026-12-06 단지 카드(동·층): 8번째 = 동(등기 뒤 채워짐, 0093), dg = 건축물대장 동별 [동, 지상 층수, 세대수](0094)
    const g = await db.query('SELECT dong, floors, hhld, apt_seq s FROM complex_dong WHERE apt_seq = ANY($1::text[])', [s]).catch(() => ({ rows: [] }));
    const pt = many ? await db.query('SELECT apt_seq s, area_group ag, peak_10k p, trough_10k t FROM complex_metrics WHERE apt_seq = ANY($1::text[]) AND peak_10k > 0 AND trough_10k > 0', [s]).catch(() => ({ rows: [] })) : { rows: [] };
    res.setHeader('Cache-Control', 'private, max-age=3600');
    const m = Object.fromEntries(s.map(k => [k, { d: [], dg: [] }]));
    r.rows.filter(x => x.w !== false).forEach(x => m[x.s].d.push([x.d, x.ag, x.fl, x.p, x.dt, null, x.rg, x.dg]));   // 6번째 칸은 비움(화면에서 분양권·입주권 표시 칸), 7번째 = 등기 1/0
    g.rows.forEach(x => m[x.s].dg.push([x.dong, x.floors, x.hhld]));
    if (many) { const now = Math.floor((Date.now() + 9 * 36e5) / 864e5), from = CY_FROM.slice(2).replace(/-/g, '');
      s.forEach(k => { m[k].cy = cycle(r.rows.filter(x => x.s === k && x.d >= from).map(x => [x.d, x.ag, x.fl, x.p, x.dt]), Object.fromEntries(pt.rows.filter(x => x.s === k).map(x => [x.ag, Math.round((x.t / x.p - 1) * 1000) / 10])), now); }); }
    return res.status(200).json(many ? { m } : m[s[0]]);
  } catch (e) {
    return res.status(500).json({ error: 'db' });
  } finally {
    await db.end();
  }
};
module.exports.cycle = cycle;
