from datetime import date
from collector.volume import shown_months


def test_months_follow_today():
    ms = dict(shown_months(date(2026, 12, 27)))
    assert list(ms)[0] == "202001" and list(ms)[-1] == "202612"
    assert not ms["202610"] and ms["202611"] and ms["202612"]


def test_month_closes_30_days_after_its_end():
    assert dict(shown_months(date(2026, 12, 30)))["202611"]        # 30일째까지 신고 기한
    assert not dict(shown_months(date(2026, 12, 31)))["202611"]


def test_year_turn():
    assert [m for m, _ in shown_months(date(2027, 1, 2))][-2:] == ["202612", "202701"]


def test_compute_has_no_fixed_month_list():
    src = open("tools/prototype/compute.py", encoding="utf-8").read()
    assert "20261" not in src.replace("2026-1", "")
