// 시장 탭 '핵심 신호'를 완성된 화면에서 그대로 읽어 JSON 으로 (jobs/signal_alert.py 가 부름, 2026-12-22).
// 판정식을 파이썬으로 베끼지 않는다 → 알림과 화면이 어긋나지 않게.
//   NODE_PATH=<playwright> node tools/prototype/sig_read.js <화면 폴더> <기록.json> <결과.json>
// 기록·결과에는 사용자가 고른 지역이 들어 있다(비공개) → 화면 출력에는 아무 이름도 찍지 않는다.
const { chromium } = require('playwright');
const http = require('http'), fs = require('fs'), path = require('path');

const [dir, stIn, out] = [path.resolve(process.argv[2]), process.argv[3], process.argv[4]];
const TYPES = { '.html': 'text/html; charset=utf-8', '.json': 'application/json', '.js': 'text/javascript' };
const srv = http.createServer((q, r) => {
  const u = decodeURIComponent(q.url.split('?')[0]), f = path.join(dir, u === '/' ? 'index.html' : u);
  if (u.startsWith('/api/')) { r.statusCode = 401; return r.end('{}'); }
  if (!f.startsWith(dir) || !fs.existsSync(f)) { r.statusCode = 404; return r.end(); }
  r.setHeader('content-type', TYPES[path.extname(f)] || 'application/octet-stream'); r.end(fs.readFileSync(f));
});

(async () => {
  let b;
  try {
    await new Promise(ok => srv.listen(0, '127.0.0.1', ok));
    b = await chromium.launch();
    const p = await b.newPage();
    await p.route(/oapi\.map\.naver\.com|fonts\.(googleapis|gstatic)\.com/, rt => rt.abort());
    await p.addInitScript(st => { Object.keys(st).forEach(k => localStorage.setItem(k, JSON.stringify(st[k]))); }, JSON.parse(fs.readFileSync(stIn, 'utf8')));
    await p.goto(`http://127.0.0.1:${srv.address().port}/`);
    await p.waitForFunction(() => document.body.classList.contains('hc-b') || document.body.classList.contains('hc-fail'), null, { timeout: 60000 });
    const got = await p.evaluate(() => MK_OPTS.map(([k]) => { store.set('v2-mkreg', k); window.HC_SIG = null; signals(); return { key: k, ...window.HC_SIG }; }));
    if (!got.length || got.some(x => !x.turn)) throw new Error('판정을 못 읽음');
    got[0].wave = await p.evaluate(() => window.HC_WV || null);   // 하락 번짐: 관심 지역마다 오름·멈춤·내림
    fs.writeFileSync(out, JSON.stringify(got), { mode: 0o600 });
  } catch (e) {
    console.error('신호 읽기 실패: ' + String(e.message || e).split('\n')[0].slice(0, 160)); process.exitCode = 1;
  } finally { if (b) await b.close(); srv.close(); }
})();
