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
