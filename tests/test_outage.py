"""바깥 서버가 끊겼을 때(2026-12-21): 성공으로 끝나거나 '못 찾음'으로 굳지 않아야 한다."""

import io
import urllib.error
from datetime import date

import pytest

from collector import sgis
from collector.sources import molit as M
from jobs import bldg, geo, presale, right_deals


@pytest.mark.parametrize("err,cls", [
    (TimeoutError(), sgis.SgisUnreachable), (urllib.error.URLError("refused"), sgis.SgisUnreachable), (ConnectionResetError(), sgis.SgisUnreachable),
    (urllib.error.HTTPError("u", 500, "x", {}, io.BytesIO()), sgis.SgisError)])
def test_sgis_tells_outage_from_bad_address(monkeypatch, err, cls):
    def boom(*a, **k):
        raise err
    monkeypatch.setattr(sgis.urllib.request, "urlopen", boom)
    s = sgis.Sgis("k", "s", sleep=lambda n: None)
    s.token = "t"
    with pytest.raises(sgis.SgisError) as e:
        s.geocode("서울특별시 송파구 가락동 1")
    assert type(e.value) is cls


class FakeDb:
    def __init__(self):
        self.sql = []

    def query(self, s):
        self.sql.append(s)
        return []


def _presale(monkeypatch, geocode):
    db, calls = FakeDb(), []

    class Sg:
        def geocode(self, addr):
            calls.append(addr)
            return geocode(len(calls))

    def sel(_db, q):
        if "SELECT house_no, address" in q:
            return [{"house_no": str(i), "address": f"서울특별시 송파구 가락동 {i}번지"} for i in range(1, 6)]
        return [{"n": 0}] if "count(*)" in q else []
    monkeypatch.setenv("DATA_GO_KR_SERVICE_KEY", "k")
    item = {"house_no": "9", "name": "n", "address": "a", "area": "서울", "households": 1, "move_in_ym": "202801",
            "notice_date": "2026-12-01", "house_type": "h", "imprmn": "N"}
    monkeypatch.setattr(presale, "fetch", lambda *a, **k: [item])
    monkeypatch.setattr(presale, "parse_item", lambda it: it)
    monkeypatch.setattr(presale, "select", sel)
    monkeypatch.setattr(presale, "Sgis", Sg)
    after = []
    for f in ("link_totals", "react", "load_plan", "prices", "price_ratio", "recent"):
        monkeypatch.setattr(presale, f, lambda *a, _f=f, **k: after.append(_f) or 0)
    assert presale.run(db, 100) == 0
    return [s for s in db.sql if "UPDATE presale SET lat" in s], calls, after


def test_presale_stops_geocoding_on_outage_and_keeps_going(monkeypatch):
    def geo(n):
        if n == 1:
            return {"x": "127.1", "y": "37.5"}
        raise sgis.SgisUnreachable("TimeoutError")
    ups, calls, after = _presale(monkeypatch, geo)
    text = "\n".join(ups)
    assert len(calls) == 2                                   # 첫 끊김에서 멈춤
    assert "house_no = '1'" in text and "'none'" not in text   # 받은 것은 저장, 나머지는 비워 둠
    assert after == ["link_totals", "react", "load_plan", "prices", "price_ratio", "recent"]   # 뒤 단계는 그대로


def test_presale_bad_address_is_still_none(monkeypatch):
    def geo(n):
        raise sgis.SgisError("errCd=-200")
    ups, _, _ = _presale(monkeypatch, geo)
    assert "\n".join(ups).count("geo_method = 'none'") == 5


@pytest.mark.parametrize("err,rc", [(M.Unreachable("connection failed"), 2), (M.QuotaExceeded("429"), 0)])
def test_right_deals_outage_is_failure(monkeypatch, err, rc):
    def boom(*a):
        raise err
    linked = []
    monkeypatch.setattr(right_deals.M, "fetch_rights", boom)
    monkeypatch.setattr(right_deals, "link", lambda db: linked.append(1))
    monkeypatch.setattr(right_deals, "match_presale", lambda db: 0)
    monkeypatch.setattr(right_deals, "select", lambda *a: [{"n": 0, "linked": 0, "ip": 0}])
    assert right_deals.run(FakeDb(), ["11710"], 1) == rc and linked == [1]


def test_empty_presale_answer_is_failure_and_writes_nothing(monkeypatch):
    monkeypatch.setenv("DATA_GO_KR_SERVICE_KEY", "k")
    monkeypatch.setattr(presale, "fetch", lambda *a, **k: [])
    db = FakeDb()
    assert presale.run(db, 10) == presale.recent(db, "k") == presale.prices(db, "k") == 2 and db.sql == []


def test_presale_error_body_raises_without_key(monkeypatch):
    monkeypatch.setattr(presale.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b'{"code": -4, "msg": "x"}'))
    with pytest.raises(OSError) as e:
        presale.fetch("서울", "SECRETKEY")
    assert "code=-4" in str(e.value) and "SECRETKEY" not in str(e.value)


def _rights(monkeypatch, fail):
    """fail(시군구, 몇 번째 호출) → 던질 예외 또는 None. (부른 시군구 목록, 저장 횟수, link 횟수)를 돌려준다."""
    calls, saved, linked = [], [], []

    def fetch(rc, ym):
        calls.append(rc)
        e = fail(rc, calls.count(rc))
        if e:
            raise e
        return [rc]
    monkeypatch.setattr(right_deals.M, "fetch_rights", fetch)
    monkeypatch.setattr(right_deals, "keyed", lambda rows: rows)
    monkeypatch.setattr(right_deals, "save", lambda db, rows, b: saved.extend(rows))
    monkeypatch.setattr(right_deals, "link", lambda db: linked.append(1))
    monkeypatch.setattr(right_deals, "match_presale", lambda db: 0)
    monkeypatch.setattr(right_deals, "select", lambda *a: [{"n": 0, "linked": 0, "ip": 0}])
    return calls, saved, linked


R3 = ["11110", "11140", "11170"]


def test_right_deals_skips_dropped_region_and_retries_at_end(monkeypatch):
    calls, saved, linked = _rights(monkeypatch, lambda rc, n: M.ConnFailed("connection failed") if rc == "11140" and n == 1 else None)
    assert right_deals.run(FakeDb(), R3, 1) == 0
    assert calls == ["11110", "11140", "11170", "11140"] and saved == ["11110", "11170", "11140"] and linked == [1]


def test_right_deals_region_still_dropped_is_failure_with_name(monkeypatch, capsys):
    calls, saved, linked = _rights(monkeypatch, lambda rc, n: M.ConnFailed("connection failed") if rc == "11140" else None)
    assert right_deals.run(FakeDb(), R3, 1) == 2
    assert calls.count("11140") == 2 and saved == ["11110", "11170"] and linked == [1]
    assert "서울 중구" in capsys.readouterr().err


def test_right_deals_outage_during_retry_is_failure(monkeypatch, capsys):
    def fail(rc, n):
        return None if rc != "11140" else M.ConnFailed("connection failed") if n == 1 else M.Unreachable("connection failed")
    _, saved, linked = _rights(monkeypatch, fail)
    assert right_deals.run(FakeDb(), R3, 1) == 2 and saved == ["11110", "11170"] and linked == [1]
    assert "서울 중구" in capsys.readouterr().err


def test_right_deals_blocked_stops_at_once(monkeypatch):
    calls, _, linked = _rights(monkeypatch, lambda rc, n: M.ApiError("HTTP 403"))   # 막힘은 건너뛰며 계속 부르지 않는다
    assert right_deals.run(FakeDb(), R3, 1) == 2 and calls == ["11110"] and linked == [1]


def test_one_dropped_call_is_conn_failed_not_unreachable(monkeypatch):
    def boom(*a, **k):
        raise ConnectionResetError()
    monkeypatch.setattr(M.urllib.request, "urlopen", boom)
    monkeypatch.setattr(M.time, "sleep", lambda n: None)
    monkeypatch.setattr(M, "_conn_fails", 0)
    monkeypatch.setattr(M, "_pause_i", 0)
    monkeypatch.delenv(M.DOWN_ENV, raising=False)
    with pytest.raises(M.ConnFailed) as e:
        M.fetch_rights("11110", "202612", "secret-key")
    assert "secret-key" not in str(e.value)


@pytest.mark.parametrize("job", ["run", "run_atch", "run_dong"])
def test_bldg_outage_stops_cleanly_and_keeps_received(monkeypatch, capsys, job):
    """12-24: stop_why 를 불러오지 않아 NameError 로 끝났다(코드 1 → 뒤 단계가 또 기다림, 받은 묶음도 저장 못 함)."""
    todo = [{"apt_seq": "a1", "bjd_code": "1", "jibun": "1"}, {"apt_seq": "a2", "bjd_code": "1", "jibun": "2"}]
    monkeypatch.setattr(bldg, "select", lambda db, q: todo if "LIMIT" in q else [] if "user_state" in q else [
        dict.fromkeys(("n", "found", "plat", "left", "multi"), 0)])

    def fetch(bjd, jibun):
        if jibun == "2":
            raise M.Unreachable("connection failed")
        return {"src": "none"} if job == "run" else None
    db = FakeDb()
    assert getattr(bldg, job)(db, 10, date(2026, 12, 25), fetch) == 2
    assert "접속 불가로 중단" in capsys.readouterr().err
    assert "'a1'" in "\n".join(db.sql)


def _geo(monkeypatch, geocode):
    todo = [{"apt_seq": f"a{i}", "region_code": "11710", "umd_name": "가락동", "jibun": str(i), "road_addr": None, "bjd_code": "1171010700",
             "kapt_road": None} for i in range(1, 6)]
    monkeypatch.setattr(geo, "select", lambda db, q: todo if "LIMIT" in q else [{"n": 0}])
    calls = []

    class Sg:
        def geocode(self, addr):
            calls.append(addr)
            return geocode(len(calls))
    monkeypatch.setattr(geo, "moved_to", lambda: "new.example")
    monkeypatch.setattr(geo.time, "sleep", lambda n: None)
    db = FakeDb()
    return geo.run_geocode(db, Sg(), 10, False, date(2026, 12, 30)), calls, "\n".join(db.sql)


def test_geo_stops_at_first_outage_and_keeps_received(monkeypatch, capsys):
    """12-22·12-29: SGIS 가 응답하지 않는데 단지마다 3분씩 약 1시간을 기다렸다."""
    def g(n):
        if n == 1:
            return {"x": "127.1", "y": "37.5", "leg_cd": "1171010700"}
        raise sgis.SgisUnreachable("URLError")
    rc, calls, sql = _geo(monkeypatch, g)
    assert rc == 2 and len(calls) == 2 + len(geo.OUTAGE_PAUSES)   # 같은 주소만 쉬며 다시 해 보고 실패로 끝남
    assert "'a1'" in sql and "'a2'" not in sql and "'none'" not in sql   # 받은 것은 저장, 나머지는 비워 둬 다음 날 다시
    cap = capsys.readouterr()
    assert "접속 불가" in cap.err and "new.example" in cap.out


def test_geo_short_outage_recovers(monkeypatch):
    """2026-12-30: 02:51 끊김 → 02:53 정상. 쉬었다 다시 하면 다섯 곳 다 받고 성공으로 끝난다."""
    def g(n):
        if n in (2, 3):
            raise sgis.SgisUnreachable("URLError")
        return {"x": "127.1", "y": "37.5", "leg_cd": "1171010700"}
    rc, calls, sql = _geo(monkeypatch, g)
    assert rc == 0 and len(calls) == 7 and all(f"'a{i}'" in sql for i in range(1, 6)) and "'none'" not in sql


def test_sgis_moved_to():
    """2026-12-30: 옛 주소는 첫 화면만 새 주소로 넘겼다(302). 새 서버 이름을 알려 주고, 키는 보내지 않는다."""
    seen = []

    def op(code, loc=None):
        def f(url, timeout):
            seen.append(url)
            raise urllib.error.HTTPError(url, code, "x", {"Location": loc} if loc else {}, io.BytesIO())
        return f
    old = "https://old.example/OpenAPI3"
    assert sgis.moved_to(old, op(302, "https://new.example/")) == "new.example"
    assert sgis.moved_to(old, op(302, "https://old.example/x")) is None and sgis.moved_to(old, op(302, "/x")) is None
    assert sgis.moved_to(old, op(503)) is None
    assert set(seen) == {"https://old.example/"}

    def down(url, timeout):
        raise TimeoutError()
    assert sgis.moved_to(old, down) is None


def test_geo_bad_address_error_goes_on(monkeypatch):
    def g(n):
        raise sgis.SgisError("errCd=-200")
    rc, calls, _ = _geo(monkeypatch, g)
    assert rc == 1 and len(calls) == 5


def test_outage_mark_stays_and_not_for_limits(monkeypatch, tmp_path):
    """2027-01-01: 접속 불가를 겪으면 표시를 남기고(뒤 단계가 성공해도 그대로), 호출 한도(429)로는 남기지 않는다 → 다시 받기는 무응답일 때만."""
    seen = tmp_path / "seen"
    monkeypatch.setenv("HC_DOWN_SEEN", str(seen))
    monkeypatch.delenv(M.DOWN_ENV, raising=False)
    monkeypatch.setattr(M, "_conn_fails", 0)
    monkeypatch.setattr(M, "_pause_i", 0)

    def limit(*a, **k):
        raise urllib.error.HTTPError("u", 429, "x", {}, io.BytesIO())
    monkeypatch.setattr(M.urllib.request, "urlopen", limit)
    with pytest.raises(M.QuotaExceeded):
        M._get("https://example.invalid", {})
    assert not seen.exists()
    for _ in range(M.UNREACHABLE_AFTER):
        M.conn_failed("TimeoutError")
    M.note_ok()
    assert seen.read_text() == "TimeoutError"
