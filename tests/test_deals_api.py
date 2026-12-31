"""web/api/deals.js: ss=단지,단지,… 로 여러 곳을 한 번에(2026-12-28, 단지마다 따로 부르다 DB 접속 수를 넘겨 실패). node 가 있을 때만."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).parent.parent / "web" / "api" / "deals.js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node 없음")

CODE = r"""
const src = require('fs').readFileSync(process.argv[1], 'utf8'); let n = 0, down = false;
const D = [{ d: '261201', ag: 59, fl: '3', p: 100, dt: 0, rg: 1, dg: '101', s: '99999-1' }, { d: '261101', ag: 84, fl: '9', p: 200, dt: 1, rg: 0, dg: null, s: '99999-2' }];
function Client() {} Client.prototype.connect = async () => { n++; if (down) throw new Error('max clients'); }; Client.prototype.end = async () => {};
Client.prototype.query = async (q, p) => ({ rows: /complex_metrics/.test(q) ? [] : /complex_dong/.test(q) ? [{ dong: '101', floors: 20, hhld: 80, s: '99999-1' }].filter(x => p[0].includes(x.s)) : D.filter(x => p[0].includes(x.s)) });
const m = {}; new Function('module', 'require', src)(m, () => ({ Client })); process.env.HC_KEY = 'K';
(async () => { const out = []; for (const [q, key, dn] of JSON.parse(process.argv[2])) { n = 0; down = !!dn; let code, body; const res = { setHeader() {}, status(c) { code = c; return this; }, json(b) { body = b; return this; } };
  await m.exports({ headers: { 'x-hc-key': key }, query: q }, res); out.push([code, body, n]); } console.log(JSON.stringify(out)); })();
"""


def test_many_in_one_request():
    many = ",".join(f"99999-{i}" for i in range(41))
    q = [[{"ss": "99999-1,99999-2,99999-3"}, "K"], [{"s": "99999-1"}, "K"], [{"ss": many}, "K"], [{"ss": "99999-1,x"}, "K"], [{"ss": "99999-1"}, "틀림"], [{"ss": "99999-1"}, "K", 1]]
    out = subprocess.run(["node", "-e", CODE, str(JS), json.dumps(q)], capture_output=True, text=True, check=True)
    a, one, over, bad, key, down = json.loads(out.stdout)
    assert a[0] == 200 and a[2] == 1                                                   # 접속 한 번
    assert a[1]["m"]["99999-1"] == {"d": [["261201", 59, "3", 100, 0, None, 1, "101"]], "dg": [["101", 20, 80]], "cy": {}}
    assert a[1]["m"]["99999-2"]["d"][0][3] == 200 and a[1]["m"]["99999-3"] == {"d": [], "dg": [], "cy": {}}
    assert {**one[1], "cy": {}} == a[1]["m"]["99999-1"]                                              # 옛 화면 모양 그대로
    assert (over[0], bad[0], key[0], down[0]) == (400, 400, 401, 500)


CYC = r"""
const m = { exports: {} }; new Function('module', 'require', require('fs').readFileSync(process.argv[1], 'utf8'))(m, () => ({ Client() {} }));
const [rows, past, now] = JSON.parse(process.argv[2]); console.log(JSON.stringify(m.exports.cycle(rows, past, Date.UTC(2000 + +now.slice(0, 2), +now.slice(2, 4) - 1, +now.slice(4)) / 864e5)));
"""


def cyc(rows, past, now="261230"):
    return json.loads(subprocess.run(["node", "-e", CYC, str(JS), json.dumps([rows, past, now])], capture_output=True, text=True, check=True).stdout)


def test_cycle():
    """관심 탭 '하락': 3건 가운데 값의 최고 = 고점. 1층·직거래·너무 싼 거래는 빼고, 옆 평형(±3)은 같이 셈"""
    R = [["260110", 59, 5, 100, 0], ["260210", 59, 5, 110, 0], ["260310", 59, 9, 120, 0], ["260401", 59, 5, 300, 1], ["260402", 59, 1, 300, 0],
         ["260403", 59, 7, 50, 0], ["260901", 58, 5, 105, 0], ["261001", 59, 5, 90, 0], ["261101", 59, 5, 99, 0]]
    c = cyc(R, {"59": -30.5})
    assert c["59"] == [110, "2603", 99, 3, -30.5]
    assert c["58"][4] == -30.5                       # 지난 하락장이 없는 평형은 가장 가까운(±2) 평형 값
    assert cyc(R[:2], {}) == {}                       # 3건이 안 되면 고점 없음
    far = cyc([["250101", 59, 5, 100, 0], ["250201", 59, 5, 100, 0], ["261201", 59, 5, 100, 0]], {})
    assert far == {}                                 # 3건이 240일 안에 없으면 안 셈


OLD = r"""
const zlib = require('zlib'), src = require('fs').readFileSync(process.argv[1], 'utf8'), m = {}, seen = []; process.env.HC_KEY = 'K'; let st = 200;
const H = 'deal_key,apt_seq,apt_name,region_code,contract_month,contract_date,area_m2,floor,price_10k,deal_type,is_cancelled';
const T = [H, 'a,99999-1,"가,나",99999,202001,2020-01-05,59.99,3,100,중개,0', 'b,99999-1,다,99999,202203,2022-03-02,84.9,-1,200,직거래,0', 'c,99999-1,다,99999,202203,2022-03-03,59.9,4,300,중개,1',
  'd,99999-11,다,99999,202203,2022-03-04,59.9,4,400,중개,0', 'e,99999-1,다,99999,202204,2022-04-04,150.1,4,500,중개,0', ''].join('\r\n');
global.fetch = async (u) => { seen.push(u); return { status: st, ok: st === 200, arrayBuffer: async () => zlib.gzipSync(T) }; };
new Function('module', 'require', src)(m, (k) => (k === 'pg' ? { Client: function () { throw new Error('db'); } } : require(k)));
(async () => { const out = []; for (const [q, key, s] of [[{ old: '1', s: '99999-1' }, 'K', 200], [{ old: '1', s: '99999-1' }, 'x', 200], [{ old: '1', ss: '99999-1,99999-2' }, 'K', 200], [{ old: '1', s: '99999-1' }, 'K', 404], [{ old: '1', s: '99999-1' }, 'K', 500]]) {
  st = s; let c, b; const res = { setHeader() {}, status(x) { c = x; return this; }, json(x) { b = x; return this; } }; await m.exports({ headers: { 'x-hc-key': key }, query: q }, res); out.push([c, b]); }
  console.log(JSON.stringify([out, seen])); })();
"""


def test_old_deals():
    """실거래 '3년·2020년부터': DB 를 열지 않고 시군구 과거 파일에서 그 단지만. 취소·큰 평형은 빼고, 밖으로는 시군구 번호만 나간다"""
    out, seen = json.loads(subprocess.run(["node", "-e", OLD, str(JS)], capture_output=True, text=True, check=True).stdout)
    assert out[0] == [200, {"d": [["220302", 84, -1, 200, 1, None, 0, None], ["200105", 59, 3, 100, 0, None, 0, None]]}]
    assert [o[0] for o in out[1:]] == [401, 400, 200, 502] and out[3][1] == {"d": []}
    assert len(seen) == 3 and all(u.endswith("/deals_hist_99999.csv.gz") and "99999-1" not in u for u in seen)
