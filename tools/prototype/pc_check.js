// 휴대폰·PC 두 화면의 숫자가 같은지 견줌(2026-12-26 '묶어서 만들기'): 계산은 한 벌인데 그리기가 둘이라, 한쪽만 고치면 여기서 걸린다.
// 같은 페이지를 400px ↔ 1440px 로 바꿔 가며 상세(기준 시세·급매선·최저 호가·전세가율)와 관심(기준 시세·1년·최저 호가), 시장(변동 표·신호·금리)·찾기(예산·후보)·계획(필요 현금·부족·조건·재산세)을 읽음. 로그에 단지 이름을 적지 않는다(공개 저장소)
const PHONE = { width: 400, height: 900 }, PC = { width: 1440, height: 900 };
const phoneDaily = () => { const t = document.querySelector('#dHead').innerText, g = (r) => (t.match(r) || [])[1] || null;
  return { '기준 시세': g(/기준 시세\s*([\d.,]+[억만])/), '급매선': g(/급매선\s*([\d.,]+[억만])/), '최저 호가': g(/호가 최저\s*([\d.,]+[억만])/), '전세가율': g(/전세가율 ([\d]+%)/), all: document.querySelector('#daily .tab').innerText }; };
const pcDailyNow = () => { const o = Object.fromEntries([...document.querySelectorAll('#pdSt > div')].map(d => [d.querySelector('dt').innerText.trim(), (d.querySelector('dd').textContent.trim().match(/^[\d.,]+[억만%]/) || [''])[0]]));   // 급매선 = 가격 그림의 선 이름, 최저 호가 = 맨 위 큰 숫자
  o['급매선'] = (((document.querySelector('#pdDist svg') || {}).textContent || '').match(/급매선\s*([\d.,]+[억만])/) || [])[1]; o['최저 호가'] = /가장 싼 매물/.test(document.querySelector('#pdBigS').textContent) ? document.querySelector('#pdBig').textContent.trim() : null; return o; };
const phoneWatch = () => Object.fromEntries([...document.querySelectorAll('#wList .irow')].map(r => [r.querySelector('.open').dataset.s, { pr: (r.querySelector('.pr') || {}).innerText || '', low: ((r.innerText.match(/최저 호가 ([\d.,]+[억만])/)) || [])[1] || null, y1: ((r.innerText.match(/1년 ([+\-−][\d.]+%)/)) || [])[1] || null }]));
const pcWatchNow = () => { PA.pwcol('m'); const H = [...document.querySelectorAll('#pwTab thead th')].map(x => x.textContent.replace(/[↑↓↕\s]/g, '')), at = (r, k) => r.cells[H.indexOf(k)];   // 열 순서는 화면 폭·고른 칸에 따라 달라서 제목으로 찾음. 1년은 반올림해 보여서 정확한 값은 말풍선에서. 호가와 1년이 함께 있는 '환금성' 칸으로 봄
  return Object.fromEntries([...document.querySelectorAll('#pwTab tbody tr')].map(r => { const ax = r.querySelector('svg[data-t]'), t = ax ? ax.dataset.t : '', y = at(r, '1년').querySelector('[data-t]'), lo = at(r, '호가').querySelector('b');
    return [r.querySelector('.nm[data-s]').dataset.s, { pr: (t.match(/시세 ([\d.,]+[억만])/) || [])[1], y1: y ? (y.dataset.t.match(/[+\-−][\d.]+%/) || [])[0] : null, low: lo ? lo.textContent.trim() : null }]; })); };

// 시장·찾기·계획: [이름, 값] 순서쌍을 같은 이름으로 읽어 견줌
const phoneRest = {
  home: () => { const T = (s) => (document.querySelector(s) || {}).innerText || '', o = {}, g = T('#sigs');
    o['1년 변동'] = (T('#headline').match(/[+\-][\d.]+%/) || [])[0]; o['전환 신호'] = (g.match(/(\d)\/3/) || [])[1]; o['주담대 금리'] = (g.match(/주담대 금리\s*([\d.]+%)/) || [])[1];
    [...document.querySelectorAll('#perTab tr')].map(r => [...r.cells].map(c => c.innerText.trim())).filter(c => c.length === 5 && /^[+\-]?[\d.]+$/.test(c[4])).forEach(c => { o['변동 ' + c[0]] = c.slice(1).join(' '); }); return o; },
  find: () => { const v = [...document.querySelectorAll('#bKpis .kpi .v')].map(e => e.innerText.trim()), o = { '볼 수 있는 집값': v[0], '받을 수 있는 주담대': v[1], '월 상환': v[2], '총 대출 이자': v[3], '부대비용': v[4], '후보 수': (document.querySelector('#cCount').innerText.match(/[\d,]+곳/) || [])[0] };
    [...document.querySelectorAll('#cList .irow')].slice(0, 10).forEach((r, i) => { o['후보 ' + (i + 1)] = r.querySelector('.heart').dataset.s + ' ' + (r.querySelector('.pr').innerText.match(/[\d.]+억/) || [])[0]; }); return o; },
  plan: () => { const X = (s) => document.querySelector(s).innerText.trim(), o = { '가진 돈': X('#pSeed'), '살 수 있는 집값': X('#pMax'), '움직일 때': (X('#pCondTab').match(/(\d+)곳이 조건/) || [, '0'])[1] };
    [...document.querySelectorAll('#pWhenTab tr')].map(r => [...r.cells].map(c => c.innerText.trim())).filter(c => c.length === 4 && /억$/.test(c[1])).forEach((c, i) => { o['필요 현금 ' + (i + 1)] = c[1].split('\n')[0] + ' ' + (c[2] === '–' ? '살 수 있음' : c[2].replace(/\s+/g, ' ')); }); return o; } };
const pcRest = {
  home: () => { const k = [...document.querySelectorAll('#phSt > div')].map(d => [d.querySelector('dt').innerText, d.querySelector('dd').innerText.trim()]), f = (re) => (k.find(x => re.test(x[0])) || [])[1], o = { '1년 변동': (document.querySelector('#phS').innerText.match(/1년 전보다는 ([+\-][\d.]+%)/) || [])[1], '전환 신호': (f(/전환 신호/) || '')[0], '주담대 금리': (f(/금리/) || '').match(/^[\d.]+%/)[0] };
    const S = () => document.querySelector('#phReg select'), v0 = S().value, P = {}; for (const v of [...S().options].map(x => x.value)) { S().value = v; S().dispatchEvent(new Event('change', { bubbles: true })); [...document.querySelectorAll('#phReg tbody tr:not(.sep)')].forEach(r => { const g = r.querySelector('.nm').dataset.v, n = g === 'seoul' ? '서울' : g === 'sudo' ? '수도권' : rn(g); (P[n] = P[n] || []).push(r.cells[3].innerText.replace('%', '').trim()); }); }   // 기간을 하나씩 골라 네 기간을 모두 읽음
    S().value = v0; S().dispatchEvent(new Event('change', { bubbles: true })); Object.entries(P).forEach(([n, a]) => { o['변동 ' + n] = a.join(' '); }); return o; },
  find: () => { const v = [...document.querySelectorAll('#pfSt dd')].map(e => { const c = e.cloneNode(true); c.querySelectorAll('small').forEach(x => x.remove()); return c.textContent.trim(); }), o = { '볼 수 있는 집값': (document.querySelector('#pfH').innerText.match(/[\d.,]+억/) || [])[0], '받을 수 있는 주담대': v[0], '월 상환': v[1], '총 대출 이자': v[2], '부대비용': v[3], '후보 수': (document.querySelector('#pfN').innerText.match(/[\d,]+곳/) || [])[0] };
    [...document.querySelectorAll('#pfTab tbody tr')].slice(0, 10).forEach((r, i) => { o['후보 ' + (i + 1)] = r.querySelector('.nm[data-s]').dataset.s + ' ' + (r.cells[r.cells.length - 2].innerText.match(/[\d.]+억/) || [])[0]; }); return o; },
  plan: () => { const X = (s) => document.querySelector(s).innerText.trim(), o = { '가진 돈': X('#ppSeed'), '살 수 있는 집값': X('#ppMax'), '움직일 때': (X('#ppS').match(/이상 맞는 곳은 (\d+)곳/) || [])[1] };
    [...document.querySelectorAll('#ppTab tbody tr')].forEach((r, i) => { o['필요 현금 ' + (i + 1)] = (r.querySelector('svg').getAttribute('aria-label').match(/[\d.,]+[억만]/) || [])[0] + ' ' + r.cells[3].innerText.trim() + (/%$/.test(r.cells[r.cells.length - 1].innerText.trim()) ? ' ' + r.cells[r.cells.length - 1].innerText.trim() : ''); }); return o; } };
const SUBS = { home: '#phTabs', find: null, plan: '#ppTabs' }, KO = { home: '시장', find: '찾기', plan: '계획' };

// page: 자료까지 불러온 화면. max: 견줄 단지 수. 돌려주는 값: { bad: [문제], n: 견준 숫자 수, cx }
module.exports = async (page, { max = 5, areas = ['84', '59'], wait = 60 } = {}) => {
  const bad = [], say = (m) => { if (bad.length < 12) bad.push(m); }; let n = 0, cx = 0;
  const size = async (v) => { await page.setViewportSize(v); await page.waitForTimeout(wait); };
  const eq = (w, a, b) => { if (a == null) return; n++; if (a !== b) say(`PC 숫자가 휴대폰과 다름: ${w} (${a} ↔ ${b})`); };
  const click = (q) => page.evaluate((s) => document.querySelector(s).click(), q);
  for (const ar of areas) {
    await size(PHONE); await click(`#watch .areaSeg button[data-v="${ar}"]`);
    await click('#tabbar button[data-t="watch"]'); await page.waitForTimeout(wait * 3);
    const w = await page.evaluate(phoneWatch); await size(PC); const W = await page.evaluate(pcWatchNow);
    if (Object.keys(w).length !== Object.keys(W).length) say(`PC 관심 단지 수가 다름(${ar}㎡): ${Object.keys(w).length} ↔ ${Object.keys(W).length}`);
    Object.keys(w).forEach((s, i) => { const a = w[s], b = W[s]; if (!b) return; const at = `관심 ${i + 1}번째 ${ar}㎡ `; if (/^[\d.]+억$/.test(a.pr)) eq(at + '시세', a.pr, b.pr); eq(at + '최저 호가', a.low, b.low); eq(at + '1년', a.y1, b.y1); });
    await size(PHONE); await click('#tabbar button[data-t="daily"]'); await page.waitForTimeout(wait * 3);
    const L = await page.evaluate((m) => [...document.querySelectorAll('#dSel option')].map(o => o.value).slice(0, m), max);
    for (let i = 0; i < L.length; i++) {
      await size(PHONE); for (const _ of [0, 1]) { await page.evaluate((s) => { const e = document.querySelector('#dSel'); e.value = s; e.dispatchEvent(new Event('change', { bubbles: true })); }, L[i]); await page.waitForTimeout(wait); }   // 두 번: 늦게 온 자료까지 그려진 뒤 견줌
      const a = await page.evaluate(phoneDaily); await size(PC); const b = await page.evaluate(pcDailyNow), at = `상세 ${i + 1}번째 ${ar}㎡ `; cx++;
      ['기준 시세', '급매선', '최저 호가', '전세가율'].forEach((k) => eq(at + k, a[k], b[k]));
      for (const t of await page.evaluate(() => [...document.querySelectorAll('#pdTabs button')].filter(x => !x.hidden && x.dataset.v).map(x => x.dataset.v))) {   // 안쪽 탭마다: 내용이 있고 옆으로 넘치지 않음
        await click(`#pdTabs button[data-v="${t}"]`);
        const v = await page.evaluate(() => { const q = [...document.querySelectorAll('#pcD .p-bd')].filter(x => !x.hidden)[0], R = q.getBoundingClientRect(); return { len: q.innerText.trim().length, over: document.documentElement.scrollWidth - innerWidth, out: [...q.children].some(c => { const r = c.getBoundingClientRect(); return [...c.querySelectorAll('table, .p-r, .seg, svg')].some(e => { const k = e.getBoundingClientRect(); return k.width && k.right > r.right + 1.5; }); }), nan: /NaN|undefined|Infinity/.test(q.innerText) }; });
        if (v.len < 20) say(at + t + ' 칸이 비어 있음'); if (v.over > 0 || v.out) say(at + t + ' 칸이 옆으로 넘침'); if (v.nan) say(at + t + ' 칸에 깨진 값');
      }
      await click('#pdTabs button[data-v="ask"]'); await size(PHONE);
      if ((await page.evaluate(phoneDaily)).all !== a.all) say(at + "PC 에 다녀온 뒤 휴대폰 화면이 달라짐");
    }
  }
  for (const T of ['home', 'find', 'plan']) {
    await size(PHONE); await click(`#tabbar button[data-t="${T}"]`); await page.waitForTimeout(wait * 5);
    const a = await page.evaluate(phoneRest[T]), t0 = await page.evaluate((s) => document.querySelector(`#${s} .tab`).innerText, T);
    await size(PC); const b = await page.evaluate(pcRest[T]);
    Object.keys(a).forEach(k => eq(`${KO[T]} ${/^(변동|후보 \d)/.test(k) ? k.split(' ')[0] + ' 줄' : k}`, a[k], b[k]));
    for (const v of SUBS[T] ? await page.evaluate((s) => [...document.querySelectorAll(s + ' button')].filter(x => !x.hidden).map(x => x.dataset.v), SUBS[T]) : [null]) {
      if (v) await click(`${SUBS[T]} button[data-v="${v}"]`); await page.waitForTimeout(wait);
      const r = await page.evaluate(() => { const q = [...document.querySelectorAll('.tab-page:not([hidden]) .p-bd')].find(x => !x.hidden) || document.querySelector('.tab-page:not([hidden]) .pcv'); return { len: q.innerText.trim().length, over: document.documentElement.scrollWidth - innerWidth, out: [...q.children].some(c => { const R = c.getBoundingClientRect(); return [...c.querySelectorAll('table, .p-r, .seg, svg')].some(e => { const k = e.getBoundingClientRect(); return k.width && k.right > R.right + 1.5; }); }), nan: /NaN|undefined|Infinity/.test(q.innerText) }; });
      const at = `${KO[T]} ${v || ''} `; if (r.len < 20) say(at + '칸이 비어 있음'); if (r.over > 0 || r.out) say(at + '칸이 옆으로 넘침'); if (r.nan) say(at + '칸에 깨진 값');
    }
    if (SUBS[T]) await click(`${SUBS[T]} button`);
    await size(PHONE); await page.waitForTimeout(wait * 2); if ((await page.evaluate((s) => document.querySelector(`#${s} .tab`).innerText, T)) !== t0) say(KO[T] + ' PC 에 다녀온 뒤 휴대폰 화면이 달라짐');
  }
  return { bad, n, cx };
};
