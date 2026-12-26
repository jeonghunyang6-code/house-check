"""collector.db.PsqlSession(psql 하나 열어 두기) — PsqlDb 와 같은 결과. HC_TEST_PG_URL(빈 로컬 DB) 있을 때만."""

import os

import pytest

from collector.db import DbError, PsqlDb, PsqlSession, select

URL = os.environ.get("HC_TEST_PG_URL")
pytestmark = pytest.mark.skipif(not URL, reason="HC_TEST_PG_URL 없음")


def test_same_as_psqldb_and_survives_errors():
    one, s = PsqlDb(URL), PsqlSession(URL)
    try:
        s.query("DROP TABLE IF EXISTS hc_sess_t; CREATE TABLE hc_sess_t (k int primary key, v text)")   # 끝 ';' 없어도
        s.query("BEGIN; INSERT INTO hc_sess_t VALUES (1, 'a'), (2, 'it''s'); COMMIT;")
        q = "SELECT k, v FROM hc_sess_t ORDER BY k"
        assert select(s, q) == select(one, q) == [{"k": 1, "v": "a"}, {"k": 2, "v": "it's"}]
        assert select(s, "SELECT 1 AS x WHERE false") == []
        assert s.query("UPDATE hc_sess_t SET v = 'b' WHERE k = 1;") == []
        pid = select(s, "SELECT pg_backend_pid() AS p")[0]["p"]
        assert select(s, "SELECT pg_backend_pid() AS p")[0]["p"] == pid   # 같은 접속
        # 트랜잭션 중 오류 → 되돌리고 다음 query 는 새 접속으로
        with pytest.raises(DbError, match="duplicate key"):
            s.query("BEGIN; INSERT INTO hc_sess_t VALUES (3, 'c'); INSERT INTO hc_sess_t VALUES (1, 'x'); COMMIT;")
        assert [r["k"] for r in select(s, q)] == [1, 2]
        assert select(s, "SELECT pg_backend_pid() AS p")[0]["p"] != pid
        # 출력에 표시 줄처럼 보이는 글자가 있어도
        assert select(s, "SELECT '__hc_end_x__' AS s") == [{"s": "__hc_end_x__"}]
    finally:
        s.query("DROP TABLE IF EXISTS hc_sess_t;")
        s.close()


def test_compact_rows():
    """2026-12-26: 칸 이름을 한 번만 받는다. 빈 결과·값 밀림."""
    from collector.db import DbError, PsqlDb, rows_json, select, unpack
    assert unpack([["a", "b"], [[1, None], [2, "x"]]]) == [{"a": 1, "b": None}, {"a": 2, "b": "x"}]
    assert unpack([None, None]) == [] and unpack([]) == []
    import pytest
    with pytest.raises(DbError):
        unpack([["a", "b"], [[1]]])

    class Fake(PsqlDb):
        def __init__(self):
            pass

        def query(self, sql):
            assert sql == rows_json("SELECT 1 a") + ";"
            return [["a"], [[1]]]
    assert select(Fake(), "SELECT 1 a") == [{"a": 1}]


def test_compact_rows_on_postgres():
    """빈 값·배열·중첩·줄바꿈·끝 주석·칸 이름 't'(12-11 사고)·정렬이 그대로인지 실제 psql 로."""
    import os
    url = os.environ.get("HC_TEST_PG_URL")
    if not url:
        return
    from collector.db import PsqlDb, PsqlSession, select
    q = """SELECT i AS zz, NULL::int AS n, ARRAY[1,2] AS arr, '{"b":null,"a":[1,{"c":2}]}'::jsonb AS j, true AS t, E'한"글\\n줄' AS s, 0.10::numeric AS d
      FROM generate_series(3, 1, -1) i -- 끝 주석"""
    for db in (PsqlDb(url), PsqlSession(url)):
        got = select(db, q)
        assert [r["zz"] for r in got] == [3, 2, 1]
        assert got[0] == {"zz": 3, "n": None, "arr": [1, 2], "j": {"b": None, "a": [1, {"c": 2}]}, "t": True, "s": '한"글\n줄', "d": 0.10}
        assert select(db, "SELECT 1 AS a WHERE false") == []
