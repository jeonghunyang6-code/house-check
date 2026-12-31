// 휴대폰·PC 두 화면의 숫자가 같은지 견줌(2026-12-26 '묶어서 만들기', 2026-12-30 새 휴대폰 화면): 계산과 화면 틀은 한 벌인데 그리기가 둘이라, 한쪽만 고치면 여기서 걸린다.
// 같은 페이지를 400px ↔ 1440px 로 바꿔 가며 상세·관심·시장·찾기·계획의 숫자를 읽고, 안쪽 탭마다 비었거나 옆으로 넘치거나 깨진 값이 있는지 두 폭 모두에서 봄. 로그에 단지 이름을 적지 않는다(공개 저장소)
const PHONE = { width: 400, height: 900 }, PC = { width: 1440, height: 900 };
const daily = () => { const o = Object.fromEntries([...document.querySelectorAll('#pdSt > div')].map(d => [d.querySelector('dt').textContent.trim(), (d.querySelector('dd').textContent.trim().match(/^[+\-−]?[\d.,]+[억만%]/) || [''])[0]]));
  o['급매선'] = (((document.querySelector('#pdDist svg') || {}).textContent || '').match(/급매선\s*([\d.,]+[억만])/) || [])[1] || null; o['큰 숫자'] = document.querySelector('#pdBig').textContent.trim(); return o; };
// 관심: 단지마다 [가장 싼 호가, 1년 변동(반올림)]. 휴대폰은 이름 아래 작은 글씨를 '환금성'으로 바꿔 1년을 읽음
const phoneWatch = () => { PV.m_wall = true; PA.pwcol('m'); return Object.fromEntries([...document.querySelectorAll('#pwLs li.w')].map(r => { const b = r.querySelector('.e b'), lo = b.matches('.q') ? '' : b.textContent.trim();   /* 회색 = 호가가 없어 거래가를 대신 보임 */ return [r.querySelector('.nm').dataset.s, { low: /억|만/.test(lo) ? lo : null, y1: (r.querySelector('small').textContent.match(/1년 ([+\-−]?\d+%)/) || [])[1] || null }]; })); };
const pcWatch = () => { PA.pwcol('m'); const H = [...document.querySelectorAll('#pwTab thead th')].map(x => x.textContent.replace(/[↑↓↕\s]/g, '')), at = (r, k) => r.cells[H.indexOf(k)];   // 열 순서는 화면 폭·고른 칸에 따라 달라서 제목으로 찾음
  return Object.fromEntries([...document.querySelectorAll('#pwTab tbody tr:not(.grp)')].map(r => { const lo = at(r, '호가').querySelector('b'); return [r.querySelector('.nm[data-s]').dataset.s, { low: lo ? lo.textContent.trim() : null, y1: (at(r, '1년').textContent.match(/[+\-−]?\d+%/) || [])[0] || null }]; })); };
const dl = (id) => Object.fromEntries([...document.querySelectorAll(id + ' > div')].map(d => { const c = d.querySelector('dd').cloneNode(true); c.querySelectorAll('small').forEach(x => x.remove()); return [d.querySelector('dt').textContent.trim(), c.textContent.trim()]; }));
// 시장·찾기·계획: 두 폭에서 같은 이름으로 읽어 견줌
const rest = {
  home: (ph) => { const k = dl('#phSt'), f = (re) => k[Object.keys(k).find(x => re.test(x))] || '', o = { '1년 변동': (document.querySelector('#phS').textContent.match(/1년 전보다는? ([+\-][\d.]+%)/) || [])[1], '전환 신호': f(/신호/).trim()[0], '주담대 금리': (f(/금리/).match(/^[\d.]+%/) || [])[0] };
    PV.m_reg = true; const S = () => document.querySelector('#phReg select'), v0 = S().value, P = {}, set = (v) => { S().value = v; S().dispatchEvent(new Event('change', { bubbles: true })); };
    for (const v of [...S().options].map(x => x.value)) { set(v); [...document.querySelectorAll('#phReg tbody tr:not(.sep)')].forEach(r => { const g = r.querySelector('.nm').dataset.v; (P[g] = P[g] || []).push(r.cells[2].textContent.trim() + '/' + r.cells[3].textContent.trim()); }); }   // 기간을 하나씩 골라 네 기간을 모두 읽음
    PV.m_reg = false; set(v0); Object.entries(P).forEach(([n, a]) => { o['변동 ' + n] = a.join(' '); }); return o; },
  find: (ph) => { const k = dl('#pfSt'), v = Object.values(k), o = { '볼 수 있는 집값': (document.querySelector('#pfH').textContent.match(/[\d.,]+억/) || [])[0], '받을 수 있는 주담대': v[0], '월 상환': v[1], '총 대출 이자': v[2], '부대비용': v[3], '후보 수': (document.querySelector('#pfN').textContent.match(/[\d,]+곳/) || [])[0] };
    [...document.querySelectorAll(ph ? '#pfTab li' : '#pfTab tbody tr')].slice(0, 10).forEach((r, i) => { o['후보 ' + (i + 1)] = r.querySelector('.nm[data-s]').dataset.s + ' ' + ((ph ? r.querySelector('.e b') : r.cells[r.cells.length - 2]).textContent.match(/[\d.]+억/) || [])[0]; }); return o; },
  plan: (ph) => { PV.m_when = true; if (ph) pcPlan(); else if (!PV.when) { PV.when = true; pcPlan(); } const X = (s) => document.querySelector(s).textContent.trim(), o = { '가진 돈': X('#ppSeed'), '살 수 있는 집값': X('#ppMax') };
    [...document.querySelectorAll(ph ? '#ppLs li' : '#ppTab tbody tr')].forEach(r => { const s = r.querySelector('[data-v]').dataset.v, q = ph ? r.querySelector('.e small') : r.cells[r.cells.length - 1]; o['필요 현금 ' + s] = (r.querySelector('svg').getAttribute('aria-label').match(/[\d.,]+[억만]/) || [])[0] + ' ' + ((q.textContent.match(/[+\-−]?\d+%/) || [])[0] || '–'); }); PV.when = PV.m_when = false; pcPlan(); return o; } };
const SUBS = { home: '#phTabs', find: null, plan: '#ppTabs' }, KO = { home: '시장', find: '찾기', plan: '계획' };
const pane = () => { const q = [...document.querySelectorAll('.tab-page:not([hidden]) .p-bd')].find(x => !x.hidden) || document.querySelector('.tab-page:not([hidden]) .pcv'), W = document.documentElement.clientWidth;
  return { len: q.innerText.trim().length, over: document.documentElement.scrollWidth - innerWidth, nan: /NaN|undefined|Infinity/.test(q.innerText), out: [...q.children].some(c => { const R = innerWidth < 1000 ? W : c.getBoundingClientRect().right; return [...c.querySelectorAll('table, .p-r, .seg, svg, li, button')].some(e => { const k = e.getBoundingClientRect(); return k.width && !e.closest('.nmap') && k.right > R + 1.5; }); }) }; };

// page: 자료까지 불러온 화면. max: 견줄 단지 수. 돌려주는 값: { bad: [문제], n: 견준 숫자 수, cx }
module.exports = async (page, { max = 5, areas = ['84', '59'], wait = 60 } = {}) => {
  const bad = [], say = (m) => { if (bad.length < 12) bad.push(m); }; let n = 0, cx = 0;
  await page.evaluate(`window.dl = ${dl}`);
  const size = async (v) => { await page.setViewportSize(v); await page.waitForTimeout(wait + 160); };   // 폭이 바뀌면 조금 뒤 다시 그림(z.js)
  const eq = (w, a, b) => { if (a == null || a === '') return; n++; if (a !== b) say(`PC 숫자가 휴대폰과 다름: ${w} (${a} ↔ ${b})`); };
  const click = (q) => page.evaluate((s) => document.querySelector(s).click(), q), text = () => page.evaluate(() => document.querySelector('.tab-page:not([hidden]) .pcv').innerText);
  const see = async (at) => { const r = await page.evaluate(pane); if (r.len < 20) say(at + '칸이 비어 있음'); if (r.over > 0 || r.out) say(at + '칸이 옆으로 넘침'); if (r.nan) say(at + '칸에 깨진 값'); };
  await click('#tabbar button[data-t="daily"]'); await page.waitForTimeout(wait * 5);
  const L = await page.evaluate((m) => [...document.querySelectorAll('#dSel option')].map(o => o.value).slice(0, m), max);
  for (const ar of areas) {
    await size(PHONE); await click(`#watch .areaSeg button[data-v="${ar}"]`); await click('#tabbar button[data-t="watch"]'); await page.waitForTimeout(wait * 3);
    const w = await page.evaluate(phoneWatch); await size(PC); const W = await page.evaluate(pcWatch);
    if (!Object.keys(w).length || Object.keys(w).length !== Object.keys(W).length) say(`PC 관심 단지 수가 다름(${ar}㎡): ${Object.keys(w).length} ↔ ${Object.keys(W).length}`);
    Object.keys(w).forEach((s, i) => { const a = w[s], b = W[s]; if (!b) return; const at = `관심 ${i + 1}번째 ${ar}㎡ `; eq(at + '최저 호가', a.low, b.low); eq(at + '1년', a.y1, b.y1); });
    for (let i = 0; i < L.length; i++) {
      await size(PHONE); for (const _ of [0, 1]) { await page.evaluate((s) => pcOpen(s), L[i]); await page.waitForTimeout(wait * 2); }   // 두 번: 늦게 온 자료까지 그려진 뒤 견줌
      await click('#pdTabs button[data-v="ask"]'); await page.waitForTimeout(wait); const a = await page.evaluate(daily), t0 = await text(), at = `상세 ${i + 1}번째 ${ar}㎡ `; cx++;
      const T = await page.evaluate(() => [...document.querySelectorAll('#pdTabs [role="tab"]')].filter(x => !x.hidden).map(x => x.dataset.v)), all = async (d) => { for (const t of T) { await click(`#pdTabs button[data-v="${t}"]`); await page.waitForTimeout(20); await see(`${d} ${at}${t} `); } await click('#pdTabs button[data-v="ask"]'); };
      if (i < 2) await all('휴대폰'); await size(PC); const b = await page.evaluate(daily); Object.keys(a).forEach(k => eq(at + k, a[k], b[k])); await all('PC');
      await size(PHONE); if (await text() !== t0) say(at + 'PC 에 다녀온 뒤 휴대폰 화면이 달라짐');
    }
  }
  for (const T of ['home', 'find', 'plan']) {
    await size(PHONE); await click(`#tabbar button[data-t="${T}"]`); if (SUBS[T]) await click(`${SUBS[T]} button`); await page.waitForTimeout(wait * 5);
    const a = await page.evaluate(rest[T], true), t0 = await text(); await size(PC); const b = await page.evaluate(rest[T], false);
    Object.keys(a).forEach(k => eq(`${KO[T]} ${/^(변동|후보 \d|필요 현금)/.test(k) ? k.split(' ')[0] + ' 줄' : k}`, a[k], b[k]));
    for (const [d, z] of [['PC', PC], ['휴대폰', PHONE]]) { await size(z);
      for (const v of SUBS[T] ? await page.evaluate((s) => [...document.querySelectorAll(s + ' [role="tab"]')].filter(x => !x.hidden).map(x => x.dataset.v), SUBS[T]) : [null]) { if (v) await click(`${SUBS[T]} button[data-v="${v}"]`); await page.waitForTimeout(wait * 2); await see(`${d} ${KO[T]} ${v || ''} `); }
      if (SUBS[T]) await click(`${SUBS[T]} button`); }
    await page.waitForTimeout(wait * 2); if (await text() !== t0) say(KO[T] + ' PC 에 다녀온 뒤 휴대폰 화면이 달라짐');
  }
  return { bad, n, cx };
};
