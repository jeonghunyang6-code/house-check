"""compute.py week_run: 주간 지수 연속 주수(오른 주·내린 주 모두). compute.py 는 불러오면 바로 돌기 때문에 함수만 떼어 시험."""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "tools" / "prototype" / "compute.py"


def _week_run():
    fn = next(n for n in ast.parse(SRC.read_text()).body if isinstance(n, ast.FunctionDef) and n.name == "week_run")
    ns = {}
    exec(compile(ast.Module([fn], []), str(SRC), "exec"), ns)
    return ns["week_run"]


def test_turn_down_after_rise():
    assert _week_run()([1, 2, 3, 4, 3.9]) == (1, -1, 3)   # 하락 전환: 1주 하락, 그 전 3주 상승


def test_rise_and_fall_runs():
    w = _week_run()
    assert w([1, 2, 3, 4]) == (3, 1, 0)
    assert w([3, 2, 1]) == (2, -1, 0)
    assert w([5, 4, 3, 3.5]) == (1, 1, 2)


def test_flat_and_short():
    w = _week_run()
    assert w([1, 1]) == (0, 0, 0)
    assert w([1]) == (0, 0, 0)
