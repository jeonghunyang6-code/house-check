"""build_v2.py _x59: 관심 목록 작은 그래프 대체 시계열(59㎡ 시계열 없는 단지 → 59·60 또는 전용 61~74㎡ 한 면적군).
build_v2.py 는 불러오면 바로 돌기 때문에 함수만 떼어 시험."""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "tools" / "prototype" / "build_v2.py"
Q8 = ["2024Q4", "2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1", "2026Q2", "2026Q3"]


def _x59():
    fn = next(n for n in ast.parse(SRC.read_text()).body if isinstance(n, ast.FunctionDef) and n.name == "_x59")
    ns = {}
    exec(compile(ast.Module([fn], []), str(SRC), "exec"), ns)
    return ns["_x59"]


def r(s, ag, q, p):
    return {"s": s, "ag": ag, "q": q, "p": p}


def test_skips_complex_with_59_series():
    assert _x59()([r("a", 66, "2025Q1", 1.0), r("a", 66, "2025Q2", 2.0)], {"a": [1]}, Q8) == {}


def test_prefers_59_when_two_quarters():
    rows = [r("a", 59, "2025Q1", 100.0), r("a", 59, "2026Q1", 120.0)] + [r("a", 66, q, 150.0) for q in Q8[:5]]
    assert _x59()(rows, {}, Q8)["a"][0] == 59


def test_most_quarters_then_closest_to_59():
    rows = [r("a", 66, q, 150.0) for q in Q8[:3]] + [r("a", 72, q, 160.0) for q in Q8[:3]] + [r("a", 74, q, 170.0) for q in Q8[:4]]
    assert _x59()(rows, {}, Q8)["a"][0] == 74   # 분기 수 많은 면적군
    rows = [r("b", 66, q, 150.0) for q in Q8[:3]] + [r("b", 72, q, 160.0) for q in Q8[:3]]
    ag, arr = _x59()(rows, {}, Q8)["b"]
    assert ag == 66 and arr == [150, 150, 150, None, None, None, None, None]   # 같으면 59 에 가까운 것, 8분기 자리 맞춤


def test_needs_two_quarters_and_ignores_old_quarters():
    assert _x59()([r("a", 66, "2025Q1", 1.0), r("a", 66, "2023Q1", 2.0)], {}, Q8) == {}
