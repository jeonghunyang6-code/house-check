"""db/migrations 로 만든 표는 모두 RLS, 뷰는 security_invoker (2026-12-21: 표 6개·뷰 4개가 빠져 있었다).
글자만 본다(DB 접속 없음): 파일 순서대로 읽어 마지막 상태가 잠김이어야 한다."""

import re
from pathlib import Path

MIG = Path(__file__).resolve().parents[1] / "db" / "migrations"
NAME = r"(?:public\.)?\"?(\w+)\"?"
PAT = re.compile(
    rf"(?P<drop>DROP\s+(?:TABLE|VIEW)\s+(?:IF\s+EXISTS\s+)?{NAME})"
    rf"|(?P<table>CREATE\s+(?:UNLOGGED\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?{NAME})"
    rf"|(?P<view>CREATE\s+(?:OR\s+REPLACE\s+)?(?:MATERIALIZED\s+)?VIEW\s+(?:IF\s+NOT\s+EXISTS\s+)?{NAME}(?P<opt>\s+WITH\s*\([^)]*security_invoker[^)]*\))?)"
    rf"|(?P<rls>ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?{NAME}\s+ENABLE\s+ROW\s+LEVEL\s+SECURITY)"
    rf"|(?P<inv>ALTER\s+VIEW\s+(?:IF\s+EXISTS\s+)?{NAME}\s+SET\s*\(\s*security_invoker\s*=\s*(?:true|on)\s*\))", re.I)


def unlocked(sqls: list[str]) -> list[str]:
    locked: dict[str, bool] = {}
    for sql in sqls:
        for m in PAT.finditer(re.sub(r"--[^\n]*", "", sql)):
            name = next(g for g in (m[2], m[4], m[6], m[9], m[11]) if g).lower()
            if m["drop"]:
                locked.pop(name, None)
            elif m["table"]:
                locked.setdefault(name, False)
            elif m["view"]:
                locked[name] = bool(m["opt"])
            else:
                locked[name] = True
    return sorted(k for k, ok in locked.items() if not ok)


def test_every_table_and_view_is_locked():
    files = sorted(MIG.glob("*.sql"))
    assert len(files) > 90
    assert unlocked([f.read_text(encoding="utf-8") for f in files]) == []


def test_checker_catches_missing_lock():
    assert unlocked(["CREATE TABLE IF NOT EXISTS a (x int);", "CREATE VIEW v AS SELECT 1;"]) == ["a", "v"]
    assert unlocked(["CREATE TABLE a (x int); ALTER TABLE a ENABLE ROW LEVEL SECURITY;",
                     "CREATE VIEW v WITH (security_invoker = true) AS SELECT 1;"]) == []
    # 다시 만들면 풀린다
    assert unlocked(["CREATE VIEW v AS SELECT 1; ALTER VIEW v SET (security_invoker = true);", "CREATE OR REPLACE VIEW v AS SELECT 2;"]) == ["v"]
    assert unlocked(["CREATE TABLE a (x int); -- ALTER TABLE a ENABLE ROW LEVEL SECURITY"]) == ["a"]
