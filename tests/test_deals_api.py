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
const D = [{ d: '261201', ag: 59, fl: '3', p: 100, dt: 0, rg: 1, dg: '101', s: '11740-1' }, { d: '261101', ag: 84, fl: '9', p: 200, dt: 1, rg: 0, dg: null, s: '11740-2' }];
function Client() {} Client.prototype.connect = async () => { n++; if (down) throw new Error('max clients'); }; Client.prototype.end = async () => {};
Client.prototype.query = async (q, p) => ({ rows: /complex_dong/.test(q) ? [{ dong: '101', floors: 20, hhld: 80, s: '11740-1' }].filter(x => p[0].includes(x.s)) : D.filter(x => p[0].includes(x.s)) });
const m = {}; new Function('module', 'require', src)(m, () => ({ Client })); process.env.HC_KEY = 'K';
(async () => { const out = []; for (const [q, key, dn] of JSON.parse(process.argv[2])) { n = 0; down = !!dn; let code, body; const res = { setHeader() {}, status(c) { code = c; return this; }, json(b) { body = b; return this; } };
  await m.exports({ headers: { 'x-hc-key': key }, query: q }, res); out.push([code, body, n]); } console.log(JSON.stringify(out)); })();
"""


def test_many_in_one_request():
    many = ",".join(f"11740-{i}" for i in range(41))
    q = [[{"ss": "11740-1,11740-2,11740-3"}, "K"], [{"s": "11740-1"}, "K"], [{"ss": many}, "K"], [{"ss": "11740-1,x"}, "K"], [{"ss": "11740-1"}, "틀림"], [{"ss": "11740-1"}, "K", 1]]
    out = subprocess.run(["node", "-e", CODE, str(JS), json.dumps(q)], capture_output=True, text=True, check=True)
    a, one, over, bad, key, down = json.loads(out.stdout)
    assert a[0] == 200 and a[2] == 1                                                   # 접속 한 번
    assert a[1]["m"]["11740-1"] == {"d": [["261201", 59, "3", 100, 0, None, 1, "101"]], "dg": [["101", 20, 80]]}
    assert a[1]["m"]["11740-2"]["d"][0][3] == 200 and a[1]["m"]["11740-3"] == {"d": [], "dg": []}
    assert one[1] == a[1]["m"]["11740-1"]                                              # 옛 화면 모양 그대로
    assert (over[0], bad[0], key[0], down[0]) == (400, 400, 401, 500)
