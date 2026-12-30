// 개인 기록 읽기·쓰기 (user_state, 0068). HC_KEY 를 아는 요청만. Vercel 서버 함수(Node)
// 환경 변수: DATABASE_URL(Supabase), HC_KEY(사용자가 정한 비밀 문구) — site.yml 이 배포 때 넣는다
const { Client } = require('pg');
const KEYS = /^v2-(watch2|visits|naver|nmap|area|xlinks|budget3|plan|cand|mkregs|cmp3)$/;
// 수정 시각을 고정 폭 UTC 글자(마이크로초)로 → 글자 비교 = 시각 비교
const VER_SQL = `to_char(updated_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"')`;
const VER_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$/;

// meta = [{k, u}] → ver(가장 늦은 수정 시각), need(since 뒤 바뀐 키, since 가 없거나 형식이 틀리면 전부), all(서버에 있는 키)
function pickKeys(meta, since) {
  const ok = VER_RE.test(since);
  return {
    ver: meta.reduce((m, x) => (x.u > m ? x.u : m), ''),
    need: meta.filter(x => !ok || x.u > since).map(x => x.k),
    all: meta.map(x => x.k),
  };
}

/* 호가(v2-naver)는 2.6MB 라 한 단지만 저장해도 다음에 열 때 통째로 다시 받아 첫 화면이 늦었다(2026-12-28 사용자) → 바뀐 단지만.
   naver_ts = { 단지: 저장 시각, '*': 이 시각 뒤로 빠짐없이 적혀 있음 }. 가장 늦은 시각이 v2-naver 수정 시각과 다르면(다른 길로 고침) 안 믿고 전부 받는다 */
const tsOk = (ts, u) => !!ts && typeof ts === 'object' && typeof ts['*'] === 'string' && Object.values(ts).reduce((m, x) => (x > m ? x : m), '') === u;
function changed(ts, u, since) {   // since 뒤 바뀐 단지. 믿을 수 없으면 null
  if (!VER_RE.test(since) || !tsOk(ts, u) || ts['*'] > since) return null;
  return Object.keys(ts).filter(s => s !== '*' && ts[s] > since);
}
async function patchNaver(db, patch, pb) {
  await db.query('BEGIN');
  try {
    // 잠근 뒤의 시각(clock_timestamp)을 써야 동시에 저장해도 시각이 거꾸로 가지 않는다
    const c = await db.query(`SELECT k, ${VER_SQL} u, CASE WHEN k = 'naver_ts' THEN v END v FROM user_state WHERE k IN ('v2-naver', 'naver_ts') ORDER BY k DESC FOR UPDATE`);
    const nv = c.rows.find(x => x.k === 'v2-naver'), old = nv ? nv.u : '', t0 = (c.rows.find(x => x.k === 'naver_ts') || {}).v, ts = tsOk(t0, old) ? t0 : { '*': old };
    const w = await db.query(`INSERT INTO user_state (k, v, updated_at) VALUES ('v2-naver', $1::jsonb, clock_timestamp()) ON CONFLICT (k) DO UPDATE SET v = CASE WHEN jsonb_typeof(user_state.v) = 'object' THEN user_state.v ELSE '{}'::jsonb END || EXCLUDED.v, updated_at = clock_timestamp() RETURNING ${VER_SQL.replace('updated_at', 'user_state.updated_at')} u`, [pb]);
    Object.keys(patch).forEach(s => { ts[s] = w.rows[0].u; });
    await db.query("INSERT INTO user_state (k, v) VALUES ('naver_ts', $1::jsonb) ON CONFLICT (k) DO UPDATE SET v = EXCLUDED.v, updated_at = now()", [JSON.stringify(ts)]);
    await db.query('COMMIT');
  } catch (e) { await db.query('ROLLBACK').catch(() => {}); throw e; }
}

module.exports = async (req, res) => {
  if (!process.env.HC_KEY || req.headers['x-hc-key'] !== process.env.HC_KEY) return res.status(401).json({ error: 'key' });
  const db = new Client({ connectionString: process.env.DATABASE_URL, ssl: { rejectUnauthorized: false } });
  await db.connect();
  try {
    if (req.method === 'GET') {
      const q = req.query || {};
      if (!q.d) {   // 옛 화면(sync.js 가 d 를 안 보냄): 전부
        const r = await db.query("SELECT k, v FROM user_state WHERE k LIKE 'v2-%'");
        return res.status(200).json(Object.fromEntries(r.rows.map(x => [x.k, x.v])));
      }
      // 2026-12-19: Supabase 전송량(egress) 초과 → 키별 수정 시각만 먼저(작음) 보고, 지난번 받은 뒤 바뀐 키만 값을 받는다.
      // 호가(v2-naver)가 약 1.8MB 라 사이트를 열 때마다 통째로 받던 것이 컸다
      const meta = await db.query(`SELECT k, ${VER_SQL} u FROM user_state WHERE k LIKE 'v2-%' OR k = 'buy_vals'`);   // buy_vals = 단지별 볼 값(관심 탭 '하락'). 읽기만: KEYS 에 없어 화면에서 못 고침
      const since = String(q.since || ''), P = pickKeys(meta.rows, since), { ver, all } = P;
      let need = P.need, np;
      if (q.p && need.includes('v2-naver') && VER_RE.test(since)) {   // p=1: 호가를 단지 단위로 받을 줄 아는 화면
        const t = await db.query("SELECT v FROM user_state WHERE k = 'naver_ts'"), ch = changed((t.rows[0] || {}).v, meta.rows.find(x => x.k === 'v2-naver').u, since);
        if (ch) {
          need = need.filter(k => k !== 'v2-naver');
          const g = ch.length ? await db.query("SELECT e.key s, e.value v FROM user_state, jsonb_each(user_state.v) e WHERE user_state.k = 'v2-naver' AND e.key = ANY($1::text[])", [ch]) : { rows: [] };
          np = Object.fromEntries(g.rows.map(x => [x.s, x.v]));
        }
      }
      const r = need.length ? await db.query('SELECT k, v FROM user_state WHERE k = ANY($1::text[])', [need]) : { rows: [] };
      return res.status(200).json({ ver, all, keys: Object.fromEntries(r.rows.map(x => [x.k, x.v])), np });
    }
    if (req.method === 'POST') {
      const { k, v, patch } = req.body || {};
      if (!KEYS.test(k || '')) return res.status(400).json({ error: 'k' });
      // 2026-12-14: 단지 단위 합치기(web/sync.js 호가). 맨 위 키만 바꾸고 나머지는 그대로 → 요청이 작고, 다른 탭 저장을 덮어쓰지 않음
      if (patch !== undefined) {
        if (!patch || typeof patch !== 'object' || Array.isArray(patch)) return res.status(400).json({ error: 'patch' });
        const pb = JSON.stringify(patch);
        if (Buffer.byteLength(pb) > 4e6) return res.status(413).json({ error: 'size' });
        if (k === 'v2-naver') await patchNaver(db, patch, pb);
        else await db.query("INSERT INTO user_state (k, v) VALUES ($1, $2::jsonb) ON CONFLICT (k) DO UPDATE SET v = CASE WHEN jsonb_typeof(user_state.v) = 'object' THEN user_state.v ELSE '{}'::jsonb END || EXCLUDED.v, updated_at = now()", [k, pb]);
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
module.exports.pickKeys = pickKeys;
module.exports.changed = changed;
