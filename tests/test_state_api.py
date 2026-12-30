"""web/api/state.js 와 web/sync.js 의 '바뀐 키만 받기'(2026-12-19, Supabase 전송량 초과). node 가 있을 때만.
서버: ?d=1&since=수정시각 이면 그 뒤 바뀐 키만 값, 없으면 전부. 옛 화면(d 없음)은 예전처럼 전부.
화면: 받은 수정 시각을 기억해 다음에 보내고, 이 기기에 없는 키가 있으면 한 번 전부 받는다."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).parent.parent / "web"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node 없음")

# 가짜 pg Client: user_state 행 [{k, v, u}] 를 흉내. 질의 문자열로 어느 질의인지 가림
SERVER = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const ROWS = JSON.parse(process.argv[2]), TS = JSON.parse(process.argv[4] || 'null'), calls = [];
function Client() {}
Client.prototype.connect = async () => {};
Client.prototype.end = async () => {};
Client.prototype.query = async (sql, p) => {
  calls.push(sql);
  if (/jsonb_each/.test(sql)) return { rows: p[0].map(s => ({ s, v: ROWS.find(r => r.k === 'v2-naver').v[s] })) };
  if (/'naver_ts'/.test(sql)) return { rows: TS ? [{ v: TS }] : [] };
  if (/ANY\(\$1/.test(sql)) return { rows: ROWS.filter(r => p[0].includes(r.k)).map(r => ({ k: r.k, v: r.v })) };
  if (/to_char/.test(sql)) return { rows: ROWS.map(r => ({ k: r.k, u: r.u })) };
  return { rows: ROWS.map(r => ({ k: r.k, v: r.v })) };
};
const m = {}; new Function('module', 'require', src)(m, () => ({ Client }));
process.env.HC_KEY = 'K';
(async () => {
  const out = [];
  for (const q of JSON.parse(process.argv[3])) {
    let body, code; calls.length = 0;
    const res = { status(c) { code = c; return this; }, json(b) { body = b; return this; }, end() { return this; } };
    await m.exports({ method: 'GET', headers: { 'x-hc-key': 'K' }, query: q }, res);
    out.push({ code, body, n: calls.length });
  }
  console.log(JSON.stringify(out));
})();
"""

ROWS = [
    {"k": "v2-naver", "v": {"a": 1}, "u": "2026-12-18T10:00:00.000001Z"},
    {"k": "v2-watch2", "v": ["x"], "u": "2026-12-19T01:00:00.000000Z"},
]


def _server(queries, ts=None):
    out = subprocess.run(["node", "-e", SERVER, str(WEB / "api" / "state.js"), json.dumps(ROWS), json.dumps(queries), json.dumps(ts)],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_server_old_and_delta():
    old, full, delta, none, bad = _server([{}, {"d": "1"}, {"d": "1", "since": "2026-12-18T10:00:00.000001Z"},
                                          {"d": "1", "since": "2026-12-19T01:00:00.000000Z"}, {"d": "1", "since": "어제"}])
    assert old["body"] == {"v2-naver": {"a": 1}, "v2-watch2": ["x"]}            # 옛 화면 그대로
    assert full["body"]["keys"] == {"v2-naver": {"a": 1}, "v2-watch2": ["x"]}
    assert full["body"]["ver"] == "2026-12-19T01:00:00.000000Z"
    assert sorted(full["body"]["all"]) == ["v2-naver", "v2-watch2"]
    assert delta["body"]["keys"] == {"v2-watch2": ["x"]}                           # 호가는 그대로라 안 받음
    assert none["body"]["keys"] == {} and none["n"] == 1                           # 바뀐 게 없으면 값 질의도 안 함
    assert bad["body"]["keys"].keys() == {"v2-naver", "v2-watch2"}                 # 형식이 틀리면 전부


def test_server_sends_only_changed_complexes():
    """호가는 since 뒤 바뀐 단지만(np). 시각표가 없거나 수정 시각과 안 맞거나 since 가 시각표보다 앞이면 전부, 옛 화면(p 없음)도 전부."""
    t0, u, q = "2026-12-01T00:00:00.000000Z", ROWS[0]["u"], {"d": "1", "p": "1", "since": "2026-12-10T00:00:00.000000Z"}
    full = {"v2-naver", "v2-watch2"}
    ok = {"*": t0, "a": u}
    part, plain, early = _server([q, {**q, "p": ""}, {**q, "since": "2026-11-01T00:00:00.000000Z"}], ok)
    assert part["body"]["np"] == {"a": 1} and part["body"]["keys"] == {"v2-watch2": ["x"]}
    assert plain["body"]["keys"].keys() == full and "np" not in plain["body"]
    assert early["body"]["keys"].keys() == full
    for bad in (None, {"a": u}, {"*": t0, "a": t0}):
        assert _server([q], bad)[0]["body"]["keys"].keys() == full


# 화면: 가짜 localStorage·fetch 로 sync.js 를 세 번 연다
CLIENT = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const ROWS = JSON.parse(process.argv[2]);
const store = new Map([['hc-key', 'K']]);
const localStorage = { getItem: k => store.has(k) ? store.get(k) : null, setItem: (k, v) => store.set(k, String(v)), removeItem: k => store.delete(k),
  key: i => [...store.keys()][i], get length() { return store.size; } };
const log = []; let fail = false, NP;
function fetch(url, o) {
  log.push((o && o.method || 'GET') + ' ' + url);
  if (o && o.method === 'POST') return Promise.resolve({ ok: !fail, status: fail ? 500 : 200 });
  const u = new URL(url, 'http://x'), since = u.searchParams.get('since') || '';
  const ok = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$/.test(since);
  const keys = {}; ROWS.forEach(r => { if (!ok || r.u > since) keys[r.k] = r.v; });
  const ver = ROWS.reduce((m, r) => r.u > m ? r.u : m, '');
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ver, all: ROWS.map(r => r.k), keys, np: NP }) });
}
const env = { localStorage, fetch, location: { search: '', pathname: '/' }, history: { replaceState() {} }, URLSearchParams,
  addEventListener() {}, document: { querySelectorAll: () => [] }, setTimeout, clearTimeout };
async function open() {
  const win = {}; env.window = win;
  new Function(...Object.keys(env), src)(...Object.values(env));
  await win.__stateP; return win.HC_WEB.ok;
}
(async () => {
  const r = [];
  r.push(await open()); r.push(log.splice(0));
  r.push(await open()); r.push(log.splice(0));
  store.delete('v2-watch2');                       // 이 기기에서 키 하나가 사라짐 → 다시 전부
  r.push(await open()); r.push(log.splice(0));
  r.push(store.get('v2-watch2'), store.get('hc-state-ver'));
  // 저장: 끝나기 전엔 수정 시각이 없고, 성공하면 돌아오고, 실패하면 없는 채로 → 다음에 전부
  const wait = () => new Promise(f => setTimeout(f, 450)), V = () => store.get('hc-state-ver') || null;
  const save = (k, v) => { store.set(k, JSON.stringify(v)); env.window.hcSync(k, v); };
  save('v2-watch2', ['x', 'y']); r.push(V()); await wait(); r.push(V());
  fail = true; save('v2-naver', { a: 2 }); await wait(); r.push(V());
  fail = false; save('v2-watch2', ['z']); await wait(); r.push(V());   // 다른 키가 성공해도 실패한 키가 남아 있으면 그대로 없음
  log.length = 0; await open(); r.push(log.splice(0));
  store.set('v2-naver', '{"a":1,"b":2}'); NP = { a: 9 }; await open(); r.push(JSON.parse(store.get('v2-naver')));
  console.log(JSON.stringify(r));
})();
"""


def test_client_remembers_version():
    out = subprocess.run(["node", "-e", CLIENT, str(WEB / "sync.js"), json.dumps(ROWS)], capture_output=True, text=True, check=True)
    ok1, log1, ok2, log2, ok3, log3, watch, ver, v1, v2, v3, v4, log4, merged = json.loads(out.stdout)
    assert ok1 and ok2 and ok3
    assert log1 == ["GET /api/state?d=1&p=1"]                                                    # 처음엔 전부
    assert log2 == ["GET /api/state?d=1&p=1&since=2026-12-19T01%3A00%3A00.000000Z"]              # 다음엔 수정 시각만
    assert log3 == ["GET /api/state?d=1&p=1&since=2026-12-19T01%3A00%3A00.000000Z", "GET /api/state?d=1"]
    assert json.loads(watch) == ["x"] and ver == "2026-12-19T01:00:00.000000Z"
    assert (v1, v2, v3, v4) == (None, ver, None, None)
    assert log4 == ["GET /api/state?d=1&p=1"]
    assert merged == {"a": 9, "b": 2}                                                       # 바뀐 단지만 합치고 나머지는 그대로


def test_buy_vals_read_only():
    """볼 값(buy_vals)은 비밀 문구 화면이 읽기만: 받는 목록엔 있고, 저장 허용 목록(서버 KEYS·화면 SYNC)엔 없음"""
    src = (WEB / "api" / "state.js").read_text()
    assert "OR k = 'buy_vals'" in src
    code = """const m = { exports: {} }; let n = 0; function Client() {} Client.prototype.connect = Client.prototype.end = async () => {}; Client.prototype.query = async () => { n++; return { rows: [] }; };
new Function('module', 'require', require('fs').readFileSync(process.argv[1], 'utf8'))(m, () => ({ Client })); process.env.HC_KEY = 'K';
(async () => { let c; await m.exports({ method: 'POST', headers: { 'x-hc-key': 'K' }, body: { k: 'buy_vals', v: {} } }, { status(x) { c = x; return this; }, json() { return this; }, end() { return this; } }); console.log(c, n); })();"""
    assert subprocess.run(["node", "-e", code, str(WEB / "api" / "state.js")], capture_output=True, text=True, check=True).stdout.split() == ["400", "0"]
    assert "buy_vals" not in (WEB / "sync.js").read_text()
