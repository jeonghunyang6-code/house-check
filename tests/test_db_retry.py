"""collector.db: Supabase 풀러 접속 한도(EMAXCONNSESSION)면 잠시 뒤 다시 접속, 다른 오류는 바로 실패(2026-12-16)."""

import pytest

from collector.db import POOL_WAIT, DbError, PsqlDb, PsqlSession

FULL = "psql exit 2: psql: error: ... FATAL:  (EMAXCONNSESSION) max clients reached in session mode"


@pytest.mark.parametrize("cls", [PsqlDb, PsqlSession])
def test_pool_full_retry(monkeypatch, cls):
    waits, calls = [], []
    db = cls("postgresql://x", sleep=waits.append)

    def q(sql):
        calls.append(sql)
        if len(calls) < 3:
            raise DbError(FULL)
        return [{"ok": 1}]
    monkeypatch.setattr(db, "_query", q)
    assert db.query("SELECT 1") == [{"ok": 1}] and waits == list(POOL_WAIT[:2])

    calls.clear(); waits.clear()
    monkeypatch.setattr(db, "_query", lambda sql: (_ for _ in ()).throw(DbError("psql exit 3: syntax error")))
    with pytest.raises(DbError, match="syntax"):
        db.query("SELEC 1")
    assert waits == []

    monkeypatch.setattr(db, "_query", lambda sql: (_ for _ in ()).throw(DbError(FULL)))
    with pytest.raises(DbError, match="EMAXCONNSESSION"):
        db.query("SELECT 1")
    assert waits == list(POOL_WAIT)
