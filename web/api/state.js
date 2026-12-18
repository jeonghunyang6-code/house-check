// 개인 기록 읽기·쓰기 (user_state, 0068). HC_KEY 를 아는 요청만. Vercel 서버 함수(Node)
// 환경 변수: DATABASE_URL(Supabase), HC_KEY(사용자가 정한 비밀 문구) — site.yml 이 배포 때 넣는다
const { Client } = require('pg');
const KEYS = /^v2-(watch2|visits|naver|nmap|area|xlinks|budget3|plan|cand|mkregs)$/;

module.exports = async (req, res) => {
  if (!process.env.HC_KEY || req.headers['x-hc-key'] !== process.env.HC_KEY) return res.status(401).json({ error: 'key' });
  const db = new Client({ connectionString: process.env.DATABASE_URL, ssl: { rejectUnauthorized: false } });
  await db.connect();
  try {
    if (req.method === 'GET') {
      const r = await db.query("SELECT k, v FROM user_state WHERE k LIKE 'v2-%'");
      return res.status(200).json(Object.fromEntries(r.rows.map(x => [x.k, x.v])));
    }
    if (req.method === 'POST') {
      const { k, v, patch } = req.body || {};
      if (!KEYS.test(k || '')) return res.status(400).json({ error: 'k' });
      // 2026-12-14: 단지 단위 합치기(web/sync.js 호가). 맨 위 키만 바꾸고 나머지는 그대로 → 요청이 작고, 다른 탭 저장을 덮어쓰지 않음
      if (patch !== undefined) {
        if (!patch || typeof patch !== 'object' || Array.isArray(patch)) return res.status(400).json({ error: 'patch' });
        const pb = JSON.stringify(patch);
        if (Buffer.byteLength(pb) > 4e6) return res.status(413).json({ error: 'size' });
        await db.query("INSERT INTO user_state (k, v) VALUES ($1, $2::jsonb) ON CONFLICT (k) DO UPDATE SET v = CASE WHEN jsonb_typeof(user_state.v) = 'object' THEN user_state.v ELSE '{}'::jsonb END || EXCLUDED.v, updated_at = now()", [k, pb]);
        return res.status(200).json({ ok: true });
      }
      if (v === undefined) return res.status(400).json({ error: 'k' });
      const body = JSON.stringify(v);
      if (Buffer.byteLength(body) > 4e6) return res.status(413).json({ error: 'size' });   // Vercel 요청 한도 4.5MB 안쪽(전엔 글자 200만)
      await db.query('INSERT INTO user_state (k, v) VALUES ($1, $2::jsonb) ON CONFLICT (k) DO UPDATE SET v = EXCLUDED.v, updated_at = now()', [k, body]);
      return res.status(200).json({ ok: true });
    }
    return res.status(405).end();
  } catch (e) {
    return res.status(500).json({ error: 'db' });
  } finally {
    await db.end();
  }
};
