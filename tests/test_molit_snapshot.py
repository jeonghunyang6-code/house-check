from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from collector.snapshot import apply_snapshot, keyed, open_store
from collector.sources.molit import ApiError, parse_trade_page

# 2026-10-11 공공데이터포털 실제 응답(서울 강남구 2026-08)에서 5건만 뽑은 것: 해제·직거래·등기일 있음·법인 포함
XML = (Path(__file__).parent / "fixtures" / "molit_trade_sample.xml").read_text(encoding="utf-8")


def _deals():
    deals, total = parse_trade_page(XML)
    assert total == 5
    return deals


def test_parse_cancelled_direct_and_rgst():
    deals = _deals()
    cancelled = [d for d in deals if d.is_cancelled]
    assert len(cancelled) == 1 and cancelled[0].cancel_date == date(2026, 10, 6)
    assert any(d.deal_type == "직거래" for d in deals)
    assert any(d.rgst_date is not None for d in deals)
    assert all(d.price_10k > 1000 and d.apt_seq.startswith("11680-") for d in deals)


def test_deal_key_and_area_group():
    d = _deals()[0]
    assert d.deal_key.split("|")[0] == d.apt_seq
    assert d.area_group == int(d.area_m2)


def test_error_response_raises():
    err = '<?xml version="1.0"?><OpenAPI_ServiceResponse><cmmMsgHeader><returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg></cmmMsgHeader></OpenAPI_ServiceResponse>'
    with pytest.raises(ApiError):
        parse_trade_page(err)


def test_bootstrap_leaves_first_seen_null_then_new_deal_registered():
    con = open_store()
    deals = _deals()
    assert apply_snapshot(con, "11680", "202608", deals[:3], date(2026, 10, 11), bootstrap=True) == []
    assert con.execute("SELECT COUNT(*) FROM deals WHERE first_seen_date IS NULL").fetchone()[0] == 3
    ev = apply_snapshot(con, "11680", "202608", deals, date(2026, 10, 12))
    assert {e.event for e in ev} >= {"registered"}
    new_key = [e.deal_key for e in ev if e.event == "registered"][0]
    assert con.execute("SELECT first_seen_date FROM deals WHERE deal_key=?", (new_key,)).fetchone()[0] == "2026-10-12"


def test_cancellation_detected_once_and_disappeared_marked():
    con = open_store()
    base = [d for d in _deals() if not d.is_cancelled]
    victim = base[0]
    apply_snapshot(con, "11680", "202608", base, date(2026, 10, 11), bootstrap=True)
    ev = apply_snapshot(con, "11680", "202608", [replace(victim, is_cancelled=True, cancel_date=date(2026, 10, 12))] + base[1:], date(2026, 10, 12))
    assert [(e.event, e.deal_key) for e in ev] == [("cancelled", victim.deal_key + "#0")]
    # 같은 스냅샷을 다시 반영해도 이벤트가 중복되지 않는다
    assert apply_snapshot(con, "11680", "202608", [replace(victim, is_cancelled=True, cancel_date=date(2026, 10, 12))] + base[1:], date(2026, 10, 13)) == []
    # 한 건이 응답에서 사라지면 'disappeared' 로 한 번만 표시
    ev = apply_snapshot(con, "11680", "202608", base[1:], date(2026, 10, 14))
    assert [e.event for e in ev] == ["disappeared"]
    assert apply_snapshot(con, "11680", "202608", base[1:], date(2026, 10, 15)) == []


def test_identical_keys_are_kept_as_separate_deals():
    d = next(x for x in _deals() if not x.is_cancelled)
    dup = [d, d, replace(d, is_cancelled=True, cancel_date=date(2026, 10, 1))]
    k = keyed(dup)
    assert len(k) == 3 and [x.is_cancelled for x in k.values()] == [False, False, True]
    con = open_store()
    apply_snapshot(con, "11680", "202608", dup, date(2026, 10, 11), bootstrap=True)
    assert con.execute("SELECT COUNT(*) FROM deals").fetchone()[0] == 3


def test_unreachable_after_consecutive_connection_failures():
    import urllib.request
    from collector.sources import molit

    def boom(*a, **k):
        raise ConnectionError("reset")

    orig, sleep = urllib.request.urlopen, molit.time.sleep
    urllib.request.urlopen, molit.time.sleep = boom, (lambda s: None)
    try:
        molit.note_ok()
        kinds = []
        for _ in range(molit.UNREACHABLE_AFTER):
            try:
                molit._get("https://example.invalid", {})
            except molit.ApiError as e:
                kinds.append(type(e).__name__)
        assert kinds == ["ConnFailed"] * (molit.UNREACHABLE_AFTER - 1) + ["Unreachable"]
        assert issubclass(molit.Unreachable, molit.QuotaExceeded)   # 작업들이 한도 초과처럼 멈춘다
    finally:
        urllib.request.urlopen, molit.time.sleep = orig, sleep
        molit.note_ok()


def test_connection_pause_then_recover():
    """연결 실패가 몰려 와도 1분·5분 쉬고 같은 호출을 다시 해 이어간다 (2026-10-14)."""
    import urllib.request
    from collector.sources import molit

    calls, slept = [], []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"<ok/>"

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) <= 5 * molit.UNREACHABLE_AFTER + 5:   # 3번째 호출에서 쉬고, 한 번 더 다 실패한 뒤 성공
            raise ConnectionError("reset")
        return Resp()

    orig, sleep = urllib.request.urlopen, molit.time.sleep
    urllib.request.urlopen, molit.time.sleep = flaky, slept.append
    try:
        molit.note_ok()
        kinds = []
        for _ in range(molit.UNREACHABLE_AFTER):
            try:
                kinds.append(molit._get("https://example.invalid", {}))
            except molit.ApiError as e:
                kinds.append(type(e).__name__)
        assert kinds == ["ConnFailed"] * (molit.UNREACHABLE_AFTER - 1) + ["<ok/>"]
        assert [s for s in slept if s >= 60] == list(molit.CONN_PAUSES[:2])
    finally:
        urllib.request.urlopen, molit.time.sleep = orig, sleep
        molit.note_ok()


def test_server_error_retried_then_ok(monkeypatch):
    """HTTP 5xx 는 두 번까지 쉬었다 다시 부른다(2026-12-08). 403 은 다시 부르지 않는다."""
    import io
    import urllib.error
    import urllib.request
    from collector.sources import molit

    seq, slept = [], []

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b"<ok/>"

    def fake(url, timeout=30):
        seq.append(1)
        if len(seq) <= 2:
            raise urllib.error.HTTPError(url, 500, "err", {}, io.BytesIO())
        return Resp()

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setattr(molit.time, "sleep", lambda s: slept.append(s))
    assert molit._get("https://example.invalid", {}) == "<ok/>" and len(seq) == 3 and slept == list(molit.SERVER_RETRY)

    seq.clear(); slept.clear()
    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout=30: (_ for _ in ()).throw(urllib.error.HTTPError(url, 500, "e", {}, io.BytesIO())))
    with pytest.raises(molit.ApiError):
        molit._get("https://example.invalid", {})
    assert len(slept) == len(molit.SERVER_RETRY)

    slept.clear()
    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout=30: (_ for _ in ()).throw(urllib.error.HTTPError(url, 403, "e", {}, io.BytesIO())))
    with pytest.raises(molit.ApiError):
        molit._get("https://example.invalid", {})
    assert slept == []


def test_down_file_skips_pauses_in_later_step(tmp_path, monkeypatch):
    """앞 단계가 접속 못 하고 멈추면 표시를 남기고, 뒤 단계는 쉬지 않고 한 번만 확인한 뒤 멈춘다 (2026-12-19).
    다시 접속되면 표시를 지운다."""
    import socket
    import urllib.error
    import urllib.request
    from collector.sources import molit

    down = tmp_path / "down"
    monkeypatch.setenv(molit.DOWN_ENV, str(down))
    slept = []
    ok = {"on": False}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"<ok/>"

    def net(*a, **k):
        if ok["on"]:
            return Resp()
        raise urllib.error.URLError(socket.timeout("timed out"))

    monkeypatch.setattr(urllib.request, "urlopen", net)
    monkeypatch.setattr(molit.time, "sleep", slept.append)
    molit.note_ok()
    try:
        errs = []
        for _ in range(molit.UNREACHABLE_AFTER):   # 앞 단계: 평소대로 쉬고 나서 멈춤
            try:
                molit._get("https://example.invalid", {})
            except molit.ApiError as e:
                errs.append(e)
        assert isinstance(errs[-1], molit.Unreachable) and down.exists()
        assert "TimeoutError" in str(errs[0]) and molit.stop_why(errs[-1]) == "공공데이터포털 접속 불가"
        assert molit.stop_why(molit.QuotaExceeded("HTTP 429")) == "호출 한도 초과"
        assert [s for s in slept if s >= 60] == list(molit.CONN_PAUSES)

        molit._conn_fails = molit._pause_i = 0     # 뒤 단계(새 프로세스)
        slept.clear()
        try:
            molit._get("https://example.invalid", {})
            raise AssertionError("멈춰야 함")
        except molit.Unreachable:
            pass
        assert not [s for s in slept if s >= 60]   # 긴 휴식 없음

        ok["on"] = True                           # 살아나면 표시를 지우고 평소대로
        assert molit._get("https://example.invalid", {}) == "<ok/>" and not down.exists()
    finally:
        molit.note_ok()
