from datetime import date

from collector.regions import REGIONS, select_regions
from jobs.daily import default_months, parse_months, recheck_month


def test_default_months_kst_current_and_previous():
    assert default_months(date(2026, 10, 11)) == ["202610", "202609"]
    assert default_months(date(2027, 1, 1)) == ["202701", "202612"]


def test_parse_months_ranges_and_lists():
    assert parse_months("202611-202702") == ["202611", "202612", "202701", "202702"]
    assert parse_months("202608,202609") == ["202608", "202609"]
    assert len(parse_months("202001-202512")) == 72


def test_regions_are_verified_codes():
    assert all(len(c) == 5 and c.isdigit() for c in REGIONS)
    assert len(select_regions("seoul")) == 25 and all(c.startswith("11") for c in select_regions("seoul"))
    assert set(select_regions("sudogwon")) == set(REGIONS)
    # 2026-07 인천 개편: 옛 코드(중구 28110, 동구 28140, 서구 28260)는 API 가 0건을 돌려준다
    assert not {"28110", "28140", "28260"} & set(REGIONS)
    assert select_regions("11680,41597") == ["11680", "41597"]


def test_recheck_month_rotates_over_last_year():
    from datetime import timedelta
    d0 = date(2026, 10, 18)
    got = [recheck_month(d0 + timedelta(days=i)) for i in range(10)]
    # 10일 동안 2~11개월 전 달(2025-11 ~ 2026-08)이 한 번씩 (월이 바뀌는 날 근처는 한 칸 밀릴 수 있어 같은 달 안에서 확인)
    assert sorted(got) == ["202511", "202512", "202601", "202602", "202603", "202604", "202605", "202606", "202607", "202608"]
    assert recheck_month(date(2027, 1, 5)) <= "202611"


def test_failed_cell_is_retried_at_end(monkeypatch):
    """2026-12-08: HTTP 500 이 몰린 칸은 끝에 한 번 더 받는다. 다시 받아지면 실패로 세지 않는다."""
    from collector.sources.molit import ApiError
    import jobs.daily as d

    calls = {}

    def flaky(code, ym):
        calls[(code, ym)] = calls.get((code, ym), 0) + 1
        if code == "11740" and calls[(code, ym)] == 1:
            raise ApiError("HTTP 500")
        return []

    class Boot:
        def __init__(self, *a): pass
        def __call__(self, code, ym): return False
        def mark(self, code, ym): pass

    monkeypatch.setattr(d, "FETCH", {"trade": flaky, "rent": flaky})
    monkeypatch.setattr(d, "connect", lambda *a, **k: object())
    monkeypatch.setattr(d, "BootState", Boot)
    monkeypatch.setattr(d, "apply_snapshot_pg", lambda *a, **k: [])
    monkeypatch.setattr(d, "complexes_sql", lambda *a, **k: "")
    monkeypatch.setattr(d, "RETRY_PAUSE", 0)
    rc = d.main(["--regions", "11740,41450", "--months", "202612", "--kinds", "rent", "--today", "2026-12-08"])
    assert rc == 0 and calls[("11740", "202612")] == 2 and calls[("41450", "202612")] == 1


def test_still_failing_cell_counts(monkeypatch):
    from collector.sources.molit import ApiError
    import jobs.daily as d

    def bad(code, ym):
        raise ApiError("HTTP 500")

    class Boot:
        def __init__(self, *a): pass
        def __call__(self, code, ym): return False
        def mark(self, code, ym): pass

    monkeypatch.setattr(d, "FETCH", {"trade": bad, "rent": bad})
    monkeypatch.setattr(d, "connect", lambda *a, **k: object())
    monkeypatch.setattr(d, "BootState", Boot)
    monkeypatch.setattr(d, "RETRY_PAUSE", 0)
    assert d.main(["--regions", "11740", "--months", "202612", "--kinds", "rent", "--today", "2026-12-08"]) == 1
