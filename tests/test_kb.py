from datetime import date

import pytest

from collector.sources import kb
from collector.sources.molit import ApiError


def body(code=11000):
    return {"dataBody": {"resultCode": code, "data": {"날짜리스트": ["20261207", "20261214"], "데이터리스트": [
        {"지역코드": "1100000000", "지역명": "서울", "dataList": [
            {"기준날짜": "20261207", "매수우위지수": 44.35356435, "매수자많음": 4.1410647, "매도자많음": 59.78750035, "비슷함": 36.07},
            {"기준날짜": "20261214", "매수우위지수": 42.30852402, "매수자많음": 3.60543469, "매도자많음": 61.29691067, "비슷함": 35.1}]},
        {"지역코드": "2600000000", "지역명": "부산", "dataList": [{"기준날짜": "20261214", "매수우위지수": 30.0}]},
        {"지역코드": "X", "지역명": "강남11개구", "dataList": [{"기준날짜": "20080407", "매수우위지수": None}]},
    ]}}}


def test_parse_keeps_regions_and_rounds():
    w = kb.parse(body())
    assert [(x.region, x.week_date, x.value) for x in w] == [("서울", date(2026, 12, 7), 44.35), ("서울", date(2026, 12, 14), 42.31)]
    assert w[1].more_pct == 3.61 and w[1].less_pct == 61.3


def test_parse_bad_code():
    with pytest.raises(ApiError):
        kb.parse(body(code=500))


def test_honest_user_agent():
    assert "Mozilla" not in kb.UA and "house-check" in kb.UA
