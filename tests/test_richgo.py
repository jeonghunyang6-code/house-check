"""자동 호가(collector/richgo.py·jobs/richgo_ask.py). 응답 모양은 2026-12-23 실제 응답에서 옮김(숫자는 지어냄)."""
import io
import json
import urllib.error
from datetime import date

import pytest

from collector import richgo as R
from jobs import richgo_ask as J

C = {"apt_seq": "1-1", "apt_name": "가나지에스아파트", "kapt_name": "가나지에스", "umd_name": "가나동", "jibun": "332", "road_addr": "가나로1길 54"}


def py(a, n, lo=None, hi=None, d="2026-12-23"):
    return {"private_area_m2": a, "sale_listings": {"count": n, "asking_min_manwon": lo, "asking_max_manwon": hi, "as_of": d}}


OV = {"address": {"road": "서울시 가상구 다라로2길 32 (가나동)", "jibun": "서울시 가상구 가나동 332"},
      "pyeongs": [py("25.98", 1, 80000, 80000), py("50.48~59.97", 15, 137000, 210000), py("84.19~84.27", 23, 195000, 230000), py("135.09", 0, d=None)]}


class Cl:
    def __init__(self, found=True, stop_at=None):
        self.found, self.stop_at, self.n, self.log = found, stop_at, 0, []

    def search(self, q):
        self.log.append(q)
        return [{"danji_id": "x", "address": "서울시 가상구 다른길 1"}] if self.found else []

    def overview(self, i):
        self.n += 1
        if self.stop_at == self.n:
            raise R.Stop("HTTP 429")
        return OV


def test_client_stops_on_block_and_bad_shape():
    def deny(req, timeout):
        assert "Mozilla" not in req.get_header("User-agent") and "house-check" in req.get_header("User-agent")
        raise urllib.error.HTTPError(req.full_url, 429, "x", {}, None)
    with pytest.raises(R.Stop, match="429"):
        R.Client(deny).search("a")
    with pytest.raises(R.Stop):
        R.Client(lambda req, timeout: io.BytesIO(json.dumps({"result": {"isError": True}}).encode())).search("a")


def test_client_waits_between_calls():
    waits, body = [], json.dumps({"result": {"structuredContent": {"results": []}}}).encode()
    c = R.Client(lambda req, timeout: io.BytesIO(body), sleep=waits.append)
    c.search("a"), c.search("b"), c.search("c")
    assert len(waits) == 2 and min(waits) >= 5   # 10분 120회 = 5초에 한 번


def test_same_place_needs_address():
    assert R.queries(C)[0] == "가나GS"
    assert R.same_place(C, OV["address"])            # 도로명이 달라도 동·지번이 같음
    assert not R.same_place(C, {"road": "서울시 가상구 다라로 1", "jibun": "서울시 가상구 가나동 33"})
    assert not R.same_place({"umd_name": "가나동"}, {"road": None, "jibun": None})


def test_rows_and_mixed_area():
    r = R.rows(OV)["2026-12-23"]
    assert r == [[50.48, 59.97, 15, 137000, 210000], [84.19, 84.27, 23, 195000, 230000]]   # 40㎡ 아래·0건 빠짐
    assert J.pick(r, 84) == (23, 195000, 230000)
    assert J.pick(r, 59) is None                     # 50㎡ 가 섞여 최저가 59㎡ 것이 아님


def test_run_saves_and_retries():
    st, t = {}, date(2026, 12, 23)
    out = J.run([C], st, Cl(), t)
    assert out["ok"] == 1 and st["m"]["1-1"] == ["x", "2026-12-23"] and J.series(st, "1-1", 84) == [("2026-12-23", 23, 195000, 230000)]
    c = Cl()
    J.run([C], st, c, t)
    assert not c.log                                 # 한 번 찾은 단지는 다시 찾지 않음
    st = {}
    assert J.run([C], st, Cl(found=False), t)["no"] == 1
    c = Cl()
    assert J.run([C], st, c, date(2026, 12, 30))["no"] == 1 and not c.log   # 못 찾은 곳은 30일 뒤에
    assert J.run([C], st, c, date(2027, 1, 25))["ok"] == 1


def test_run_stops_but_keeps_what_it_has():
    st = {}
    out = J.run([C, {**C, "apt_seq": "1-2"}, {**C, "apt_seq": "1-3"}], st, Cl(stop_at=2), date(2026, 12, 23))
    assert out == {"all": 3, "ok": 1, "no": 0, "stop": "HTTP 429"} and list(st["s"]) == ["1-1"]


def test_prune_keeps_month_ends():
    v = {d: [] for d in ("2025-10-01", "2026-08-04", "2026-08-28", "2026-11-03", "2026-11-06", "2026-12-22")}
    assert list(J.prune(v, date(2026, 12, 23))) == ["2026-08-28", "2026-11-03", "2026-11-06", "2026-12-22"]


def test_not_in_public_files():
    """숫자는 비밀 문구로 잠긴 user_state 에만 — 공개 data.json 을 만드는 쪽은 이 키를 읽지 않는다."""
    from pathlib import Path
    root = Path(__file__).parents[1]
    for f in ("tools/prototype/extract.py", "tools/prototype/build_v2.py"):
        assert J.KEY not in (root / f).read_text(encoding="utf-8")
    js = (root / "web/api/state.js").read_text(encoding="utf-8")
    assert "ask|" not in js.split("KEYS = ")[1].split(";")[0]   # 화면에서 덮어쓰지 못함
