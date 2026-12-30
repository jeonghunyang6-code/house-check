"""볼 값 알림(collector/buyval.py): 거래·호가 글, 새로 내려온 것만, 보낸 뒤에만 기억, 오류가 나도 원래 알림은 감."""
from collector import buyval as V
from collector.db import DbError
from jobs import notify as N
from jobs.notify import eok

D = {"s": "99999-1", "ag": 59, "val": 100000, "floor": 4, "p": 102800, "cd": "2026-12-05", "kind": None, "name": "가나<단지", "prev": 107300}
A = {"s": "99999-1", "ag": 59, "val": 100000, "d": "2026-12-30", "p": 98000, "fl": "저", "name": "가나단지", "p2": 101000, "age": 1}


def test_deal_text():
    near, hit = V.deal_text([D, {**D, "p": 100000, "prev": None, "kind": "입주권"}], eok)
    assert near.split("\n")[:4] == ["👀 <b>볼 값에 가까워요</b>", "가나&lt;단지 59㎡ 4층", "<b>10.28억</b> 거래 · 볼 값 10억 (+2.8%)", "12.05 계약 · 앞 거래보다 4,500만 낮음"]
    assert hit.split("\n")[0].startswith("🎯") and hit.split("\n")[2] == "<b>10억</b> 거래 · 볼 값 10억" and "입주권" in hit
    assert V.deal_text([D] * 7, eok)[-1] == "… 외 2건\n"


def test_ask_only_when_newly_below():
    k = "99999-1|59"
    out = V.ask_text([A], {k: 103000}, eok)
    assert len(out) == 1 and "지난 저장 10.3억에서 5,000만 내림" in out[0] and "그다음 싼 매물은 10.1억" in out[0] and "(−2.0%)" in out[0] and "저층" in out[0]
    assert V.ask_text([A], {}, eok) == [] and V.ask_text([A], {k: 99000}, eok) == [] and V.ask_text([{**A, "p": 100500}], {k: 103000}, eok) == []


def test_daily_keeps_until_marked(monkeypatch):
    monkeypatch.setattr(V, "new_deals", lambda db, days: [])
    monkeypatch.setattr(V, "asks", lambda db: [A])
    monkeypatch.setattr(V, "seen", lambda db: {"99999-1|59": 103000, "99999-2|84": 5})
    keep = []
    assert len(V.daily(None, 1, eok, keep)) == 1 and keep == [{"99999-1|59": 98000, "99999-2|84": 5}]


def test_failure_does_not_block_or_leak(monkeypatch, capsys):
    def boom(*a):
        raise DbError("psql exit 3: LINE 1: 비밀값")
    monkeypatch.setattr(V, "select", boom)
    keep = []
    assert V.daily(None, 1, eok, keep) == [] and keep == [] and V.weekly(None, eok) == []
    assert "비밀값" not in capsys.readouterr().err


def test_main_marks_after_send(monkeypatch):
    marks = []

    class Db:
        def query(self, sql): return []
    monkeypatch.setattr(N, "connect", lambda b: Db())
    monkeypatch.setattr(N, "select", lambda db, sql: [])
    monkeypatch.setattr(N.T, "flush", lambda db: 0)
    monkeypatch.setattr(N, "daily", lambda d, o, a, n, b: b.append({"x|1": 1}) or "글")
    monkeypatch.setattr(N.buyval, "mark", lambda db, keep: marks.append(keep))
    monkeypatch.setattr(N.T, "send", lambda d, t, force=False: "quiet")
    assert N.main(["daily"]) == 0 and marks == []
    monkeypatch.setattr(N.T, "send", lambda d, t, force=False: "sent")
    assert N.main(["daily"]) == 0 and marks == [[{"x|1": 1}]]


def test_no_private_values_in_sql():
    """단지·값은 DB 안에서만 합친다: SQL 글에 단지번호 꼴이 없어야 함."""
    import re
    assert not re.search(r"\d{5}-\d", V._J)
