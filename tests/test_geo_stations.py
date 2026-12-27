from jobs import geo


def test_link_stations_fills_only_empty(monkeypatch):
    sent = []

    class FakeDb:
        def query(self, sql):
            sent.append(sql)

    def fake_select(db, sql):
        if "FROM station" in sql:
            return [{"name": "가역", "lines": "1호선", "lat": "37.500", "lng": "127.000"}, {"name": "나역", "lines": "2호선", "lat": "37.510", "lng": "127.000"}]
        assert "station_name IS NULL" in sql
        return [{"apt_seq": "x-1", "lat": "37.508", "lng": "127.000"}, {"apt_seq": "x-2", "lat": "36.900", "lng": "127.000"}]

    monkeypatch.setattr(geo, "select", fake_select)
    assert geo.link_stations(FakeDb()) == 1          # 5km 안에 역이 없는 x-2 는 빈칸으로 둔다
    assert len(sent) == 1 and "'나역'" in sent[0] and "x-2" not in sent[0]
    assert "c.station_name IS NULL" in sent[0]       # 이미 있는 값은 덮어쓰지 않는다


def test_link_stations_nothing_to_do(monkeypatch):
    class FakeDb:
        def query(self, sql):
            raise AssertionError("쓸 것이 없으면 쓰지 않는다")

    monkeypatch.setattr(geo, "select", lambda db, sql: [])
    assert geo.link_stations(FakeDb()) == 0
