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
