// 상세 탭 최근 실거래 6개월 보기·호가 그래프 실거래 ◆ (2026-10-28 사용자 요청). HC_KEY 를 아는 요청만, 단지 하나씩.
// data.json 에 6개월치를 넣으면 모든 단지면 너무 크고, 관심 단지만 넣으면 공개 파일에 관심 단지 목록이 드러나서 여기서 준다.
// 기준 시세 주별 계산(60일 → 90 → 180일)에 쓰도록 6개월 + 180일. 2026-11-21: 관심 탭 '시세 흐름 겹쳐 보기'(2년 + 3개월 창)로 760일, 등기 여부 추가. [계약일 YYMMDD, 평형, 층, 가격(만원), 직거래 1/0]
const { Client } = require('pg');

module.exports = async (req, res) => {
  if (!process.env.HC_KEY || req.headers['x-hc-key'] !== process.env.HC_KEY) return res.status(401).json({ error: 'key' });
  // 2026-12-28: 화면을 열 때 단지마다 따로 부르면 DB 접속 수를 넘겨 일부가 실패 → ss=단지,단지,…(최대 40곳)로 한 번에. s=단지 하나는 옛 화면용
  const q = req.query || {}, many = !!q.ss, L = String(q.ss || q.s || '').split(','), s = many ? L : L.slice(0, 1);
  if (!s.length || L.length > (many ? 40 : 1) || !s.every(x => /^\d{5}-\d{1,8}$/.test(x))) return res.status(400).json({ error: 's' });
  const db = new Client({ connectionString: process.env.DATABASE_URL, ssl: { rejectUnauthorized: false } });
  try {
    await db.connect();
    const r = await db.query(`SELECT to_char(contract_date, 'YYMMDD') d, area_group ag, floor fl, price_10k p, CASE WHEN deal_type = '직거래' THEN 1 ELSE 0 END dt,
        CASE WHEN rgst_date IS NOT NULL THEN 1 ELSE 0 END rg, apt_dong dg, apt_seq s
      FROM deals WHERE apt_seq = ANY($1::text[]) AND NOT is_cancelled AND contract_date >= (now() AT TIME ZONE 'Asia/Seoul')::date - 760
      AND area_group BETWEEN 40 AND 135 ORDER BY contract_date DESC`, [s]);
    // 2026-12-06 단지 카드(동·층): 8번째 = 동(등기 뒤 채워짐, 0093), dg = 건축물대장 동별 [동, 지상 층수, 세대수](0094)
    const g = await db.query('SELECT dong, floors, hhld, apt_seq s FROM complex_dong WHERE apt_seq = ANY($1::text[])', [s]).catch(() => ({ rows: [] }));
    res.setHeader('Cache-Control', 'private, max-age=3600');
    const m = Object.fromEntries(s.map(k => [k, { d: [], dg: [] }]));
    r.rows.forEach(x => m[x.s].d.push([x.d, x.ag, x.fl, x.p, x.dt, null, x.rg, x.dg]));   // 6번째 칸은 비움(화면에서 분양권·입주권 표시 칸), 7번째 = 등기 1/0
    g.rows.forEach(x => m[x.s].dg.push([x.dong, x.floors, x.hhld]));
    return res.status(200).json(many ? { m } : m[s[0]]);
  } catch (e) {
    return res.status(500).json({ error: 'db' });
  } finally {
    await db.end();
  }
};
