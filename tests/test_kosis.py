import json
from pathlib import Path

import pytest

from collector.market import unemployment
from collector.sources.kosis import parse
from collector.sources.molit import ApiError

FIX = Path(__file__).parent / "fixtures" / "kosis_unemp_sample.json"


def test_parse_sample():
    pts = parse(json.loads(FIX.read_text()))   # 2026-01~08 계절조정 실업률 실제 응답
    assert len(pts) == 8 and pts[0] == ("202601", 3.0) and pts[-1] == ("202608", 2.7)


def test_parse_errors():
    assert parse({"err": "30", "errMsg": "데이터가 존재하지 않습니다."}) == []
    with pytest.raises(ApiError):
        parse({"err": "11", "errMsg": "인증키 오류"})


def test_unemployment_bands_and_b4():
    u = unemployment(parse(json.loads(FIX.read_text())))
    assert (u.period, u.rate, u.chg_3m, u.band, u.b4_met) == ("202608", 2.7, -0.1, "안정", False)
    assert unemployment([("202601", 3.0), ("202602", 3.1), ("202603", 3.3), ("202604", 3.5)]).b4_met   # 3개월 +0.5%p
    assert unemployment([("202601", 4.1)]).band == "경기침체" and unemployment([("202601", 4.1)]).b4_met
    assert unemployment([("202601", 6.0)]).band == "경제 위기"
    assert unemployment([]) is None


def test_from_year_to_date():
    from collector.sources.kosis import from_year_to_date
    cum = [("202511", 90.0), ("202512", 100.0), ("202601", 10.0), ("202602", 25.0), ("202604", 50.0)]
    assert from_year_to_date(cum) == [("202512", 10.0), ("202601", 10.0), ("202602", 15.0)]   # 3월이 빠져 4월은 버림


def test_call_retries_cut_off_response(monkeypatch):
    """2026-11-21 rone 실패 재현: KOSIS 응답이 중간에 끊김(IncompleteRead) → 재시도해서 받는다."""
    import http.client
    import io

    from collector.sources import kosis

    calls = []

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(url, timeout):
        calls.append(url)
        if len(calls) == 1:
            raise http.client.IncompleteRead(b"x" * 10)
        return R(b'[{"PRD_DE": "202610"}]')

    monkeypatch.setenv("KOSIS_API_KEY", "k")
    monkeypatch.setattr(kosis.urllib.request, "urlopen", fake)
    monkeypatch.setattr(kosis.time, "sleep", lambda s: None)
    assert kosis._call({"a": 1}) == [{"PRD_DE": "202610"}] and len(calls) == 2


def test_stops_asking_when_down(monkeypatch):
    """2026-12-24·25 재현: KOSIS 가 통째로 응답 없음 → 다섯 번, 한 번 물어본 뒤 그만. 한 번이라도 받으면 다시 다섯 번."""
    import io

    from collector.sources import kosis

    calls, up = [], [False]

    def fake(url, timeout):
        calls.append(url)
        if up[0]:
            return io.BytesIO(b"[]")
        raise TimeoutError

    monkeypatch.setenv("KOSIS_API_KEY", "k")
    monkeypatch.setattr(kosis.urllib.request, "urlopen", fake)
    monkeypatch.setattr(kosis.time, "sleep", lambda s: None)
    monkeypatch.setattr(kosis, "_lost", 0)
    n = []
    for _ in range(4):
        calls.clear()
        with pytest.raises(ApiError):
            kosis._call({})
        n.append(len(calls))
    assert n == [5, 1, 0, 0]
    monkeypatch.setattr(kosis, "_lost", 1)
    up[0] = True
    assert kosis._call({}) == [] and kosis._lost == 0
