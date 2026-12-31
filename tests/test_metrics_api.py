"""web/api/metrics.js 의 라이벌 격차 계산(rivalRows). node 가 있을 때만(pg 없이 함수만 불러 씀)."""
import json
import shutil
import subprocess
from pathlib import Path

JS = Path(__file__).parent.parent / "web" / "api" / "metrics.js"


def _run(H, me, rivals):
    code = ("const src = require('fs').readFileSync(process.argv[1], 'utf8'); const m = {};"
            "new Function('module', 'require', src)(m, () => ({ Client: function () {} }));"
            "const a = JSON.parse(process.argv[2]); console.log(JSON.stringify(m.exports.rivalRows(a[0], a[1], a[2])));")
    out = subprocess.run(["node", "-e", code, str(JS), json.dumps([H, me, rivals])], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_rival_rows():
    if not shutil.which("node"):
        return
    H = {"A": {"2025H1": [100, 3], "2025H2": [110, 4], "2026H1": [120, 5], "2026H2": [114, 6]},
         "B": {"2025H1": [100, 2], "2025H2": [100, 3], "2026H1": [120, 2], "2026H2": [120, 4]},    # 평소 격차 0·10·0 → 중앙 0, 지금 −5%
         "C": {"2026H2": [100, 5]},                                                                 # 겹치는 반기 1개 → 뺌
         "D": {"2025H1": [100, 1], "2026H1": [100, 3], "2026H2": [100, 3]}}                         # 1건 반기는 안 셈 → 2개 남음
    rv = _run(H, "A", [["B", "비"], ["C", "씨"], ["D", "디"]])
    assert rv == [["비", 0, -5, "2026H2", 4, 6, "B"], ["디", 20, 14, "2026H2", 3, 6, "D"]]
