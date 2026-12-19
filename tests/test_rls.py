"""마이그레이션이 만든 표는 모두 RLS 를 켠다(Supabase 가 public 표를 anon 키 REST 로 노출하므로, docs/HANDOFF.md '새 표를 만들면 RLS도 같이 켠다').
2026-12-19: 0017·0018·0019·0075·0077 에서 빠져 Supabase 주간 보안 경고가 왔음 → 0098 로 켬. 새 표를 만들고 RLS 를 잊으면 여기서 막힌다."""
import re
from pathlib import Path

MIG = Path(__file__).parent.parent / "db" / "migrations"


def _strip(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def test_every_created_table_has_rls():
    created, rls, dropped = {}, set(), set()
    for f in sorted(MIG.glob("*.sql")):
        s = _strip(f.read_text(encoding="utf-8"))
        for m in re.finditer(r"create\s+(?:unlogged\s+)?table\s+(?:if\s+not\s+exists\s+)?(?:public\.)?\"?(\w+)", s, re.I):
            created.setdefault(m.group(1).lower(), f.name)
        for m in re.finditer(r"alter\s+table\s+(?:if\s+exists\s+)?(?:only\s+)?(?:public\.)?\"?(\w+)\"?\s+enable\s+row\s+level\s+security", s, re.I):
            rls.add(m.group(1).lower())
        for m in re.finditer(r"drop\s+table\s+(?:if\s+exists\s+)?(?:public\.)?\"?(\w+)", s, re.I):
            dropped.add(m.group(1).lower())
    missing = {t: f for t, f in created.items() if t not in rls and t not in dropped}
    assert not missing, f"RLS 를 켜지 않은 표: {missing}"
