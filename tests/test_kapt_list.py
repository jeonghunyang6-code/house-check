"""K-apt 단지 목록: 응답 없던 시군구는 맨 뒤에 한 번 더 받고, 그래도 안 될 때만 실패(2026-12-30)."""
from datetime import date

from collector.sources.molit import ApiError, Unreachable
from jobs import kapt as K

D = date(2026, 12, 30)


class Db:
    def __init__(self): self.sql = []
    def query(self, q): self.sql.append(q)


def run(monkeypatch, fails, err=ApiError):
    calls = []

    def fetch(code):
        calls.append(code)
        if calls.count(code) <= fails.get(code, 0):
            raise err("connection failed")
        return [{"kaptCode": "A" + code, "kaptName": "가"}]
    monkeypatch.setattr(K, "fetch_list", fetch)
    db = Db()
    return K.run_list(db, ["11110", "11140", "11170"], D), calls, len(db.sql)


def test_failed_region_is_tried_once_more_at_the_end(monkeypatch):
    assert run(monkeypatch, {"11110": 1}) == (0, ["11110", "11140", "11170", "11110"], 3)
    assert run(monkeypatch, {"11110": 9}) == (1, ["11110", "11140", "11170", "11110"], 2)


def test_portal_down_stops_at_once(monkeypatch):
    assert run(monkeypatch, {"11140": 9}, Unreachable) == (2, ["11110", "11140"], 1)
