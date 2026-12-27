// PC '입지' 탭의 네이버 지도 칸 크기 점검(2026-12-26 '네이버 지도가 잘 안 나와'): 안 보이는 탭에서 지도를 만들면 크기 0 으로 굳어 빈 칸이 됐음.
// 진짜 지도는 여기서 부르지 않고, 만들 때·setSize 때 그 크기를 칸에 적는 가짜 지도로 '만든 크기 = 칸 크기'만 본다(진짜 지도가 그려지는지는 못 봄).
const fake = () => {
  class P { constructor(...a) { this.a = a; } } class O { setMap() {} close() {} open() {} }
  class Map { constructor(b) { this.b = b; this.setSize({ a: [b.clientWidth, b.clientHeight] }); if (b.id === 'dNmap') window.__nm = this; } setSize(s) { this.sz = s.a; this.b.style.width = s.a[0] + 'px'; this.b.style.height = s.a[1] + 'px'; } setCenter() {} setMapTypeId() {} setZoom() {} }
  window.naver = { maps: { Map, Marker: O, Circle: O, Polyline: O, InfoWindow: O, LatLng: P, Point: P, Size: P, Position: {}, MapTypeId: {}, Event: { addListener() {} } } };
};
// page: 새로 연 1440px 화면(상세 탭을 아직 안 누름). 돌려주는 값: [문제]
module.exports = async (page) => {
  const bad = [], click = (q) => page.evaluate((s) => document.querySelector(s).click(), q);
  const see = async (t) => { await page.waitForTimeout(250); const v = await page.evaluate(() => ({ card: Math.round(document.querySelector('#dMapCard').getBoundingClientRect().width), box: Math.round(document.querySelector('#dNmap').getBoundingClientRect().width), sz: window.__nm ? window.__nm.sz : null })); if (!v.sz || Math.abs(v.sz[0] - v.card) > 1 || Math.abs(v.box - v.card) > 1 || v.sz[1] < 200) bad.push(`PC 네이버 지도 칸 크기가 안 맞음(${t}): 칸 ${v.card} ↔ 지도 ${v.sz}`); };
  const pick = (i) => page.evaluate((k) => { const e = document.querySelector('#dSel'); e.value = e.options[Math.min(k, e.options.length - 1)].value; e.dispatchEvent(new Event('change', { bubbles: true })); }, i);
  await page.evaluate(() => { window.HC_MAPKEY = window.HC_MAPKEY || 'test'; });
  await click('#tabbar button[data-t="daily"]'); await page.waitForTimeout(500);
  await click('#pdTabs button[data-v="loc"]'); await see('처음');
  await pick(1); await see('단지 바꿈');
  await click('#pdTabs button[data-v="ask"]'); await pick(2); await page.waitForTimeout(150); await click('#pdTabs button[data-v="loc"]'); await see('다른 탭에서 바꾸고 돌아옴');
  await page.setViewportSize({ width: 1120, height: 900 }); await page.waitForTimeout(250); await see('창 줄임');
  await page.setViewportSize({ width: 1440, height: 900 }); await page.waitForTimeout(250); await see('창 늘림');
  // '개발 호재' 지도(2026-12-27): 만들어졌고(그림으로 안 물러났고) 칸 크기와 같은가
  const dev = async (t) => { await page.waitForTimeout(300); const v = await page.evaluate(() => { const h = document.querySelector('#dvMap'), e = h && h.querySelector('.nmap'); return e ? [Math.round(h.getBoundingClientRect().width), Math.round(e.getBoundingClientRect().width), Math.round(e.getBoundingClientRect().height)] : null; }); if (!v || v[0] < 200 || Math.abs(v[0] - v[1]) > 2 || v[2] < 300) bad.push(`개발 호재 지도 ${t}: ${v ? v.join('/') : '없음'}`); };
  await click('#pdTabs button[data-v="dev"]'); await dev('처음'); await pick(3); await dev('단지 바꿈');
  await page.setViewportSize({ width: 1120, height: 900 }); await page.waitForTimeout(250); await dev('창 줄임');
  await page.setViewportSize({ width: 1440, height: 900 }); await page.waitForTimeout(250); await dev('창 늘림');
  return bad;
};
module.exports.script = `(${fake})()`;
