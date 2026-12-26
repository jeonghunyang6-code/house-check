// 휴대폰·PC 두 화면의 숫자가 같은지 견줌(2026-12-26 '묶어서 만들기'): 계산은 한 벌인데 그리기가 둘이라, 한쪽만 고치면 여기서 걸린다.
// 같은 페이지를 400px ↔ 1440px 로 바꿔 가며 상세(기준 시세·급매선·최저 호가·전세가율)와 관심(기준 시세·1년·최저 호가)을 읽음. 로그에 단지 이름을 적지 않는다(공개 저장소)
const PHONE = { width: 400, height: 900 }, PC = { width: 1440, height: 900 };
const phoneDaily = () => { const t = document.querySelector('#dHead').innerText, g = (r) => (t.match(r) || [])[1] || null;
  return { '기준 시세': g(/기준 시세\s*([\d.,]+[억만])/), '급매선': g(/급매선\s*([\d.,]+[억만])/), '최저 호가': g(/호가 최저\s*([\d.,]+[억만])/), '전세가율': g(/전세가율 ([\d]+%)/), all: document.querySelector('#daily .tab').innerText }; };
const pcDailyNow = () => Object.fromEntries([...document.querySelectorAll('#pdSt > div')].map(d => [d.querySelector('dt').innerText.trim(), d.querySelector('dd').innerText.trim()]));
const phoneWatch = () => Object.fromEntries([...document.querySelectorAll('#wList .irow')].map(r => [r.querySelector('.open').dataset.s, { pr: (r.querySelector('.pr') || {}).innerText || '', low: ((r.innerText.match(/최저 호가 ([\d.,]+[억만])/)) || [])[1] || null, y1: ((r.innerText.match(/1년 ([+\-−][\d.]+%)/)) || [])[1] || null }]));
const pcWatchNow = () => Object.fromEntries([...document.querySelectorAll('#pwTab tbody tr')].map(r => { const c = [...r.cells].map(x => x.innerText.trim()); return [r.querySelector('.nmb').dataset.s, { pr: c[1], y1: c[2], low: c[3] }]; }));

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
      for (const t of await page.evaluate(() => [...document.querySelectorAll('#pdTabs button')].filter(x => !x.hidden).map(x => x.dataset.v))) {   // 안쪽 탭마다: 내용이 있고 옆으로 넘치지 않음
        await click(`#pdTabs button[data-v="${t}"]`);
        const v = await page.evaluate(() => { const q = [...document.querySelectorAll('#pcD .p-bd')].filter(x => !x.hidden)[0], R = q.getBoundingClientRect(); return { len: q.innerText.trim().length, over: document.documentElement.scrollWidth - innerWidth, out: [...q.children].some(c => { const r = c.getBoundingClientRect(); return [...c.querySelectorAll('table, .p-r, .seg, svg')].some(e => { const k = e.getBoundingClientRect(); return k.width && k.right > r.right + 1.5; }); }), nan: /NaN|undefined|Infinity/.test(q.innerText) }; });
        if (v.len < 20) say(at + t + ' 칸이 비어 있음'); if (v.over > 0 || v.out) say(at + t + ' 칸이 옆으로 넘침'); if (v.nan) say(at + t + ' 칸에 깨진 값');
      }
      await click('#pdTabs button[data-v="ask"]'); await size(PHONE);
      if ((await page.evaluate(phoneDaily)).all !== a.all) say(at + "PC 에 다녀온 뒤 휴대폰 화면이 달라짐");
    }
  }
  return { bad, n, cx };
};
