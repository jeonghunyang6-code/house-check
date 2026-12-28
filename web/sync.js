/* 웹 화면 저장 동기화: 처음 한 번 '주소?k=비밀문구' 로 열면 이 기기에 기억 → 서버(user_state)의 기록을 읽어 와 화면 기록으로 쓰고,
   바뀔 때마다 서버에 저장(store.set → hcSync). 비밀 문구가 없거나 틀리면 이 기기에만 저장(시안과 같음). build_v2.py --web 이 머리에 넣는다 */
(function () {
  var K = 'hc-key', SYNC = /^v2-(watch2|visits|naver|nmap|area|xlinks|budget3|plan|cand|mkregs|cmp3)$/, key = null;
  try { var q = new URLSearchParams(location.search).get('k'); if (q) { localStorage.setItem(K, q); history.replaceState(null, '', location.pathname); } key = localStorage.getItem(K); } catch (e) {}
  var W = window.HC_WEB = { key: key, ok: false };
  if (!key) return;
  // 2026-12-14: 실패를 알림(전엔 서버가 413 으로 거절해도 조용히 넘어가 포레온 호가가 이 기기에만 남았다가 사라짐)
  function send(body) { return fetch('/api/state', { method: 'POST', headers: { 'content-type': 'application/json', 'x-hc-key': key }, body: JSON.stringify(body) })
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r; })
    .catch(function (e) { if (window.toast) window.toast('⚠️ 서버 저장 실패(' + (e.message || '연결') + ') — 새로고침하면 사라져요. 다시 저장해 주세요'); throw e; }); }
  function post(k, v) { return send({ k: k, v: v }); }
  // 호가(v2-naver)는 통째로 보내면 커서(12-14 196만 자, 한도 200만) 바뀐 단지만 보낸다 → 서버가 단지 단위로 합침(api/state patch). 다른 탭 저장도 안 덮어씀
  var last = {};
  function snap(v) { var o = {}; Object.keys(v || {}).forEach(function (s) { o[s] = JSON.stringify(v[s]); }); return o; }
  function postNaver(v) {
    var gone = Object.keys(last).filter(function (s) { return !(s in v); });
    if (gone.length) return post('v2-naver', v).then(function () { last = snap(v); });   // 단지를 통째로 지운 때만 전체
    var patch = {}, n = 0; Object.keys(v).forEach(function (s) { var j = JSON.stringify(v[s]); if (last[s] !== j) { patch[s] = v[s]; n++; } });
    if (!n) return;
    return send({ k: 'v2-naver', patch: patch }).then(function () { Object.keys(patch).forEach(function (s) { last[s] = JSON.stringify(patch[s]); }); });
  }
  // 2026-10-25: 화면 코드는 data.json 이 온 뒤 돌므로(build_v2 --web 로더) 기록도 같이 비동기로 받아 둔다. 로더가 window.__stateP 를 기다림
  // 2026-12-19: Supabase 전송량 줄이기 — 지난번 받은 수정 시각(VK)을 보내 바뀐 키만 받는다(api/state ?d=1).
  // 받기에 실패하면 VK 가 지워진 채로 남아 다음에 전부 받는다(이 기기에만 남은 기록은 예전처럼 서버 기록으로 덮임)
  // 이 기기에서 고친 것이 서버에 저장되기 전(dirty)에는 VK 를 지워 둔다 → 저장에 실패하거나 바로 창을 닫으면 다음에 전부 받아, 이 기기에만 남은 기록이 서버 것처럼 보이지 않는다
  var VK = 'hc-state-ver', since = '', ver = '', dirty = {}, seq = 0;
  function mark() { try { if (ver && !Object.keys(dirty).length) localStorage.setItem(VK, ver); else localStorage.removeItem(VK); } catch (e) {} }
  try { since = localStorage.getItem(VK) || ''; localStorage.removeItem(VK); } catch (e) {}
  window.__stateP = fetch('/api/state?d=1&p=1' + (since ? '&since=' + encodeURIComponent(since) : ''), { headers: { 'x-hc-key': key } }).then(function (r) {
    if (r.status === 401) { W.bad = true; return null; }
    return r.ok ? r.json() : null;
  }).then(function (R) {   // 서버엔 있는데 이 기기에 없는 키가 있으면(지워졌거나 다른 기록) 한 번 전부 받는다
    if (!R || !R.keys || !since) return R;
    var miss = (R.all || []).filter(function (k) { return !(k in R.keys) && localStorage.getItem(k) === null; });
    return miss.length ? fetch('/api/state?d=1', { headers: { 'x-hc-key': key } }).then(function (r) { return r.ok ? r.json() : null; }) : R;
  }).then(function (R) {
    if (!R || !R.keys) return;
    var S = R.keys, all = {};
    (R.all || []).forEach(function (k) { all[k] = 1; });
    W.ok = true;
    for (var i = 0; i < localStorage.length; i++) { var k = localStorage.key(i); if (SYNC.test(k) && !all[k]) post(k, JSON.parse(localStorage.getItem(k))).catch(function () {}); }   // 서버에 없던 이 기기 기록은 올림
    Object.keys(S).forEach(function (k) { localStorage.setItem(k, JSON.stringify(S[k])); });
    // 2026-12-28: 호가는 바뀐 단지만(R.np) 받아 이 기기 기록에 합친다. 이 기기에 없으면 위(miss)에서 이미 전부 받음
    if (R.np && Object.keys(R.np).length) { var cur = JSON.parse(localStorage.getItem('v2-naver')); Object.keys(R.np).forEach(function (s) { cur[s] = R.np[s]; }); localStorage.setItem('v2-naver', JSON.stringify(cur)); }
    var nv = null; try { nv = 'v2-naver' in S ? S['v2-naver'] : JSON.parse(localStorage.getItem('v2-naver') || 'null'); } catch (e) {}
    last = snap(nv);
    ver = R.ver || ''; mark();
  }).catch(function () {});
  var t = {};
  window.hcSync = function (k, v) { if (!W.ok || !SYNC.test(k)) return; var n = dirty[k] = ++seq; mark(); clearTimeout(t[k]);
    t[k] = setTimeout(function () { Promise.resolve(k === 'v2-naver' ? postNaver(v) : post(k, v)).then(function () { if (dirty[k] === n) delete dirty[k]; mark(); }).catch(function () {}); }, 400); };
  addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('.pill.ex').forEach(function (e) { if (/이 기기/.test(e.textContent) && W.ok) e.remove(); });
  });
})();
