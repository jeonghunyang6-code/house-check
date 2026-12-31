// 배포 전 화면 점검(site.yml, 2026-10-27 사용자 요청): build_v2 --web 결과 폴더를 로컬로 열어 시장 → 찾기 → 관심 → 상세 → 계획을 눌러 보고,
// 화면 오류(pageerror)나 빈 탭이 있으면 1 로 끝나 배포를 멈춘다(어제 사이트가 그대로 남음).
//   NODE_PATH=<playwright 있는 node_modules> node tools/prototype/smoke.js house-check
// 네이버 지도·글꼴은 막는다(지도는 그림 지도로 대신 그려지는지까지 본다). 개인 기록 API 는 401(문구 없음)처럼 둔다.
const { chromium } = require('playwright');
const http = require('http'), fs = require('fs'), path = require('path');

const dir = path.resolve(process.argv[2] || 'house-check');
const TYPES = { '.html': 'text/html; charset=utf-8', '.json': 'application/json', '.js': 'text/javascript' };
const srv = http.createServer((q, r) => {
  const u = decodeURIComponent(q.url.split('?')[0]);
  if (u.startsWith('/api/')) { r.statusCode = 401; return r.end('{}'); }
  const f = path.join(dir, u === '/' ? 'index.html' : u);
  if (!f.startsWith(dir) || !fs.existsSync(f)) { r.statusCode = 404; return r.end(); }
  r.setHeader('content-type', TYPES[path.extname(f)] || 'application/octet-stream'); r.end(fs.readFileSync(f));
});

// 탭마다 '비어 있으면 안 되는' 칸
const TABS = [['home', ['#phH', '#phSt', '#phCh', '#phSig', '#phReg', '#slMkMap']], ['find', ['#pfH', '#pfSt', '#pfFoc', '#pfLst']], ['watch', ['#pwH', '#pwTab', '#pwNew']], ['daily', ['#pdNm', '#pdSt', '#pdAskP']], ['plan', ['#ppH', '#ppTab', '#fundKpis']]];

(async () => {
  await new Promise(ok => srv.listen(0, ok));
  const url = `http://127.0.0.1:${srv.address().port}/`;
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 400, height: 900 } });
  const bad = [];
  p.on('pageerror', e => bad.push('화면 오류: ' + String(e).slice(0, 300)));
  await p.route(/oapi\.map\.naver\.com|fonts\.(googleapis|gstatic)\.com/, rt => rt.abort());
  try {
    await p.goto(url);
    await p.waitForFunction(() => document.body.classList.contains('hc-b') || document.body.classList.contains('hc-fail'), null, { timeout: 60000 });
    if (await p.evaluate(() => document.body.classList.contains('hc-fail'))) bad.push('데이터를 불러오지 못함');
    for (const [t, sels] of TABS) {
      if (t === 'daily') { await p.click('#pwTab .nm'); await p.waitForTimeout(1500); } else { await p.click(`#tabbar button[data-t="${t}"]`); await p.waitForTimeout(400); }   // 단지는 관심 목록에서 이름을 눌러 엶
      for (const s of sels) {
        const n = await p.evaluate(sel => { const e = document.querySelector(sel); return !e ? -1 : sel !== '#fundKpis' && !e.offsetParent ? 0 : e.textContent.trim().length; }, s);
        if (n <= 0) bad.push(`${t} 탭 ${s} ${n < 0 ? '없음' : '비어 있음'}`);
      }
    }
    await p.evaluate(() => { go('daily'); document.querySelector('#pdTabs [data-v="loc"]').click(); }); await p.waitForTimeout(400);
    const map = await p.evaluate(() => !document.getElementById('dMap').hasAttribute('hidden') || !document.getElementById('dNmap').hidden);
    if (!map) bad.push('상세 탭 지도가 안 보임');
    // 임대 섞임(2026-12-29): 섞인 단지 전체가 실렸는지(세대수는 비공개 기록이라 여기선 글자만), 섞인 단지의 세대 글에 표시가 붙는지
    const rt = await p.evaluate(() => [RMIX.size, hhTx([...RMIX][0], 1000), hhTx('99999-1', 1000)]);
    if (rt[0] < 300 || !/\(임대/.test(rt[1]) || rt[2] !== '1,000세대') bad.push('임대 섞임 표시: ' + rt.join(' / '));
    // 휴대폰 시장 → 환금성(2026-12-27): 큰 동네 여섯 곳의 단지를 잠깐 담고 그림 셋이 그려지는지, 폭 360 에서 글이 한 줄인지, 동네를 누르면 바뀌는지
    await p.click('#tabbar button[data-t="home"]'); await p.setViewportSize({ width: 360, height: 900 });
    const lq = await p.evaluate(() => {
      const Q = D.v2_lq; if (!Q || Object.keys(Q.z || {}).length < 100) return ['동네 자료가 너무 적음']; const out = [], had = new Set(watch), box = document.getElementById('lqM');
      Object.keys(Q.z).sort((a, b) => Q.z[b][1] - Q.z[a][1]).slice(0, 6).forEach(z => watch.add(Object.keys(Q.c).find(s => Q.c[s][2] === z)));
      document.querySelector('#phTabs [data-v="l"]').click();
      if (box.querySelectorAll('svg').length !== 3 || !box.querySelector('.lqr')) out.push('그림이 덜 그려짐');
      const z = box.querySelectorAll('[data-z]'), t = box.querySelectorAll('h2')[1]; if (z.length < 6) out.push(`동네 ${z.length}곳`); else { const b = t.textContent; z[z.length - 1].dispatchEvent(new MouseEvent('click', { bubbles: true })); if (box.querySelectorAll('h2')[1].textContent === b) out.push('동네를 눌러도 안 바뀜'); }
      box.querySelectorAll('p, h2').forEach(e => { if (e.offsetHeight > 27) out.push('두 줄: ' + e.textContent.slice(0, 20)); }); if (/NaN|undefined/.test(box.innerHTML)) out.push('빈 숫자');
      [...watch].forEach(s => { if (!had.has(s)) watch.delete(s); }); document.querySelector('#phTabs [data-v="p"]').click(); return out;
    });
    const ln = lq.filter(x => x.startsWith('두 줄')); if (ln.length) console.log('휴대폰 환금성 줄바꿈(막지 않음): ' + ln.join(' / '));   // 점검 컴퓨터 글꼴이 더 넓을 수 있음
    bad.push(...lq.filter(x => !ln.includes(x)).map(x => '휴대폰 환금성: ' + x)); await p.setViewportSize({ width: 400, height: 900 });
    // 휴대폰 글 줄바꿈(2026-12-27): 따로 띄운 360px 화면에서 진짜 글꼴로 셈. 막지 않고 알리기만
    try { const f = await b.newPage({ viewport: { width: 360, height: 900 } }); await f.goto(url); await f.waitForFunction(() => document.body.classList.contains('hc-b'), null, { timeout: 60000 }); await f.evaluate(() => document.fonts.ready); await f.waitForTimeout(400);
      const w = await require('./wrap_check.js').phone(f); console.log(`휴대폰(360) 글 줄바꿈 ${w.length}칸${w.length ? ': ' + w.join(', ') : ''}`); await f.close(); } catch (e) { console.log('휴대폰 줄바꿈 점검 못 함: ' + String(e).slice(0, 120)); }
    // PC 화면(1440px): 지어낸 호가를(59㎡ 는 많이 = 매물 언덕, 84㎡ 는 적게 = 점) 넣고 다시 열어, 두 화면 숫자가 같은지 견줌(tools/prototype/pc_check.js)
    await p.evaluate(() => { const s = document.querySelector('#dSel').value, d = (n) => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10), mk = (x) => [58, 59.9, 84.9, 84.8].flatMap((ex, i) => [...Array(i < 2 ? 12 : 4).keys()].map(k => ({ p: 100000 + i * 20000 + k * 5000 - x, t: k % 4 === 3 ? '전세' : '매매', ex, fl: String(3 + k % 4 * 5), tot: 20, dir: '남향', dong: String(101 + k), conf: '' })));
      localStorage.setItem('v2-naver', JSON.stringify({ [s]: { [d(7)]: mk(0), [d(0)]: mk(3000) } })); });
    await p.reload(); await p.waitForFunction(() => document.body.classList.contains('hc-b'), null, { timeout: 60000 }); await p.waitForTimeout(500);
    const pc = await require('./pc_check.js')(p, { max: 4 }); bad.push(...pc.bad);
    if (pc.n < 20) bad.push(`PC 에서 견준 숫자가 너무 적음(${pc.n}개) → 화면 글자가 바뀌었는지 확인`);
    console.log(`PC ↔ 휴대폰 숫자 ${pc.n}개 비교(단지 ${pc.cx}번)`);
    // PC 네이버 지도 칸 크기(tools/prototype/map_check.js, 가짜 지도)
    const mc = require('./map_check.js'), q = await b.newPage({ viewport: { width: 1440, height: 900 } });
    q.on('pageerror', e => bad.push('화면 오류(PC 지도): ' + String(e).slice(0, 300)));
    await q.route(/oapi\.map\.naver\.com/, rt => rt.fulfill({ contentType: 'text/javascript', body: mc.script })); await q.route(/fonts\.(googleapis|gstatic)\.com/, rt => rt.abort());
    await q.goto(url); await q.waitForFunction(() => document.body.classList.contains('hc-b'), null, { timeout: 60000 });
    bad.push(...await mc(q));
    const wr = await require('./wrap_check.js')(q); console.log(`짧은 글 줄바꿈 ${wr.length}곳${wr.map(x => '\n  ' + x).join('')}`);   // 막지 않고 알리기만(글 길이는 날마다 바뀌는 자료에 달림)
    // 관심 → 나란히 비교(2026-12-27): 공개 단지 네 곳을 잠깐 담아 열리는지, 단지를 바꾸고 하나를 빼도 되는지. PC·휴대폰 둘 다
    for (const pc of [true, false]) {
      const f = await b.newPage({ viewport: { width: pc ? 1440 : 390, height: 900 } }), tag = pc ? 'PC' : '휴대폰', bx = pc ? '#pwCv' : '#cvM'; f.on('pageerror', e => bad.push(`화면 오류(비교 ${tag}): ` + String(e).slice(0, 300)));
      await f.goto(url); await f.waitForFunction(() => document.body.classList.contains('hc-b'), null, { timeout: 60000 }); await f.click('#tabbar button[data-t="watch"]');
      await f.evaluate(() => { watch.clear(); Object.keys(E6.s).filter(s => INFO[s] && cxRef(s)).slice(0, 4).forEach(s => watch.add(s)); drawWatch(); }); await f.click('#pcW .tb [data-a="side"]'); await f.waitForTimeout(300);
      const see = () => f.evaluate(q => { const B = document.querySelector(q); return { rows: B.querySelectorAll('.cvr, .cvx tbody tr:not(.gr)').length, line: B.querySelectorAll('svg path').length, sel: [...B.querySelectorAll('select[data-cv]')].map(x => x.value).filter(Boolean), off: [...B.querySelectorAll('.cvx tr')].filter(r => r.cells.length && Math.abs(r.lastElementChild.getBoundingClientRect().right - r.closest('table').getBoundingClientRect().right) > 3).length, nan: /NaN|undefined/.test(B.innerHTML), over: document.documentElement.scrollWidth > innerWidth }; }, bx);
      const a = await see(); if (a.rows < 9 || a.sel.length !== 3 || !a.line || a.nan || a.over || a.off) bad.push(`나란히 비교(${tag})가 덜 그려짐: 줄 ${a.rows} · 단지 ${a.sel.length} · 선 ${a.line}${a.nan ? ' · 빈 숫자' : ''}${a.over ? ' · 가로 넘침' : ''}${a.off ? ` · 칸이 밀린 줄 ${a.off}` : ''}`);
      else {   // 이름을 눌러 다른 단지로 바꾸고, 하나를 빼도 됨.
        const q = (k) => `${bx} select[data-cv="${k}"]`, nx = await f.$eval(q(0), e => [...e.options].map(o => o.value).find(v => v && v !== '-' && v !== e.value)); await f.selectOption(q(0), nx); const c = await see(); await f.selectOption(q(2), '-'); const d = await see(); if (c.sel[0] !== nx || c.nan || d.sel.length !== 2 || d.nan) bad.push(`나란히 비교(${tag}): 단지 바꾸기·빼기가 안 됨`); }
      await f.close();
    }
    // 가까운 역 두 곳(2026-12-27): 모든 단지에서 노선 이름이 풀리는지(색 없는 노선 = 자료의 새 표기), 둘째 역이 1km 안인지
    const st2 = await q.evaluate(() => { const un = new Set(); let n = 0, far = 0; Object.keys(INFO).forEach(s => { const x = near2(s); x.all.forEach(k => { if (!LNC[k]) un.add(k); }); if (x.b) { n++; if (x.b.m > 1000 || x.b.n === x.n) far++; } }); return { n, far, un: [...un] }; });
    if (!st2.n || st2.far) bad.push(`가까운 역 두 곳이 이상함: 둘째 역 ${st2.n}곳 · 잘못 ${st2.far}곳`); console.log(`둘째 역 있는 단지 ${st2.n}곳${st2.un.length ? ' · 색 없는 노선: ' + st2.un.join(', ') : ''}`);
    // PC: 검색한 단지는 상세 화면에서 열리고, 브라우저 뒤로 가기는 앞 탭으로(사이트를 나가지 않음)
    await q.click('#tabbar button[data-t="watch"]'); await q.waitForTimeout(300); await q.fill('#pcQ', '고덕'); await q.waitForTimeout(300); await q.press('#pcQ', 'Enter'); await q.waitForTimeout(800);
    const at = () => q.evaluate(() => [...document.querySelectorAll('#tabbar button')].filter(x => x.getAttribute('aria-current')).map(x => x.dataset.t).join() + (document.getElementById('detail').hidden ? '' : '+창'));
    if (await at() !== 'daily') bad.push('PC 검색 → 상세 화면이 안 열림: ' + await at());
    await q.goBack(); await q.waitForTimeout(500); if (q.url() !== url || await at() !== 'watch') bad.push('뒤로 가기가 앞 탭으로 안 감: ' + q.url());
    await q.close();
  } catch (e) {
    bad.push('점검 중 멈춤: ' + String(e).slice(0, 300));
  }
  await b.close(); srv.close();
  if (bad.length) { console.error('화면 점검 실패 → 배포하지 않음\n' + bad.join('\n')); process.exit(1); }
  console.log('화면 점검 통과(시장·찾기·관심·상세·계획, 휴대폰·PC)');
})();
