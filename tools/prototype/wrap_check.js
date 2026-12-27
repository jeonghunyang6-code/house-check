// PC 화면의 짧은 글(표 칸·단추·제목·이름표·주석)이 두 줄로 꺾이면 알림 (2026-12-27 사용자: "줄바꿈 보기 싫음, 항상 고려해줘")
// 설명 문장(li, 본문 p)과 일부러 두 줄로 둔 칸은 보지 않음. 쓰는 곳: smoke.js
const find = () => {
  const out = [], seen = new Set();
  document.querySelectorAll('.pcv').forEach(root => {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n;
    while (n = w.nextNode()) {
      const t = n.data.trim(), e = n.parentElement;
      if (!t || seen.has(t) || !e.getClientRects().length || e.closest('svg,option,script,style,.amore,.mo2,#ppStep,[id^="sl"]')) continue;
      if (!e.closest('td,th,dt,dd,button,h1,h2,h3,p.m,.kv')) continue;
      const r = document.createRange(); r.selectNodeContents(n);
      const y = [...r.getClientRects()].filter(x => x.width > 1).map(x => x.top);
      if (y.filter((v, i) => y.findIndex(z => Math.abs(z - v) < 6) === i).length > 1) { seen.add(t); out.push(t.slice(0, 50)); }
    }
  });
  return out;
};
module.exports = async (p) => {
  const bad = [], see = async (tag) => { await p.waitForTimeout(200); (await p.evaluate(find)).forEach(t => bad.push(`두 줄로 꺾인 글(${tag}): ${t}`)); };
  await p.click('#tabbar [data-t="home"]');
  for (const v of await p.$$eval('#phTabs button', a => a.map(x => x.dataset.v))) { await p.click(`#phTabs [data-v="${v}"]`); await see('시장'); }
  await p.click('#tabbar [data-t="find"]'); await see('찾기');
  await p.click('#tabbar [data-t="watch"]'); await see('관심');
  await p.evaluate(() => pcOpen(document.querySelector('#dSel').value || Object.keys(INFO)[0]));
  for (const v of ['ask', 'loc', 'dev', 'chk']) { await p.click(`#pdTabs [data-v="${v}"]`); await see('상세 ' + v); }
  await p.click('#tabbar [data-t="plan"]');
  for (const v of ['when', 'after', 'apt']) { if (await p.isVisible(`#ppTabs [data-v="${v}"]`)) { await p.click(`#ppTabs [data-v="${v}"]`); await see('계획 ' + v); } }
  return bad;
};
