from collector.linediff import compare, label, summary, unit


def test_unit_and_label():
    assert unit("101", "1204", "59.640", 80000) == ("101", 12, 4, 59.64, 80000)
    assert unit("제3동", "905", "84.9", 1) == ("3", 9, 5, 84.9, 1)
    assert unit("101", "B01", "59", 1) is None and unit("101", "1204", "59", 0) is None
    assert label([("110", 3), ("110", 4), ("111", 3), ("111", 4), ("112", 3), ("112", 4), ("101", 5)]) == "101동 5호, 110~112동 3·4호"


def _cx(top):
    return [(d, f, l, 59.9, top if d == "101" else 80000) for d in ("101", "102", "103") for f in range(2, 21) for l in (1, 2, 3, 4)]


def test_summary():
    s = summary(_cx(96000))[59]
    assert s[0] == 59.9 and s[1] == 18 and s[2] == 20 and s[3] == [["101동 1~4호", 96000], ["102·103동 1~4호", 80000]]
    assert summary(_cx(80000))[59][1] == 0
    assert compare(_cx(96000)[:4 * 19]) is None      # 라인 4개뿐
    assert 84 not in summary(_cx(96000))
