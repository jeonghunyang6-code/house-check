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


def test_link_access_uses_near_same_name(monkeypatch):
    sent = []

    class FakeDb:
        def query(self, sql):
            sent.append(sql)

    def fake_select(db, sql):
        if "FROM station_access" in sql:
            row = {"cbd_tr": 0, "ybd_min": "20.0", "ybd_tr": 1, "gbd_min": None, "gbd_tr": None}
            return [{"name": "양평", "lat": "37.5250", "lng": "126.8860", "cbd_min": "22.3", **row}, {"name": "양평", "lat": "37.4920", "lng": "127.4910", "cbd_min": "80.0", **row}]
        return [{"apt_seq": "x-1", "lat": "37.5260", "lng": "126.8860", "station_name": "양평", "station_m": 700}]

    monkeypatch.setattr(geo, "select", fake_select)
    assert geo.link_access(FakeDb()) == 1
    assert "('x-1', 32, 0, 30, 1, NULL, NULL)" in sent[0]   # 걷기 10분 + 타는 시간, 가까운 양평역


def test_door_min_far_station_is_blank():
    from collector.access import door_min
    assert door_min(2001, 10) is None and door_min(None, 10) is None and door_min(700, None) is None
