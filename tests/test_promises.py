"""공급 약속 이행(collector/promises.py)."""
from datetime import date

from collector import promises as P
from collector.newtowns import NEWTOWNS
from collector.provenance import grade
from collector.regions import REGIONS


def test_fields_and_sources():
    nt = {t.name: t for t in NEWTOWNS}
    today = date.today()
    for p in P.PROMISES:
        assert grade(p.sources) in "BC" and p.checked <= today, p.name
        assert all(c in REGIONS for c in p.region_codes) and p.what in ("첫 입주", "착공"), p.name
        dues = [s.due for s in p.steps]
        assert dues == sorted(dues) and [s.done for s in p.steps] == sorted((s.done for s in p.steps), reverse=True), p.name   # 끝난 것이 앞
        assert all(P.month_end(s.due) <= P.month_end(p.checked.isoformat()[:7]) for s in p.steps if s.done), p.name
        assert p.now >= p.first, p.name
        if p.name in nt:   # 신도시 표와 어긋나지 않게
            assert p.homes == nt[p.name].homes and p.region_codes == nt[p.name].region_codes, p.name
            if p.what == "첫 입주":
                assert p.now == nt[p.name].first_move_in, p.name
    for y, (t, (lo, hi), src) in P.STARTS_TARGET.items():
        assert lo <= hi <= t and grade(src) in "BC"


def test_overdue():
    assert P.overdue(date(2026, 12, 25)) == []
    assert P.overdue(date(2027, 6, 30)) == []
    late = P.overdue(date(2027, 7, 1))
    assert len(late) == 2 and all("지구 지정" in x for x in late)
    assert any("고덕역" in x for x in P.overdue(date(2028, 1, 1)))


def test_starts_year():
    pts = [("202512", 9.0)] + [(f"2026{m:02d}", 11_000.0) for m in range(1, 11)]
    assert P.starts_year(pts) == [2026, 268_000, 218_000, 235_000, 10, 110_000]
    assert P.starts_year(pts + [("202701", 5.0)])[0] == 2026                 # 새해 목표를 아직 안 넣었으면 지난해 결과
    assert P.starts_year([p for p in pts if p[0] != "202604"]) is None       # 달이 빠지면 합을 보이지 않음
    assert P.starts_year([]) is None
