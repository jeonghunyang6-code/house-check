"""시장 신호 알림(jobs/signal_alert.py): 바뀔 때만, 새 주간 자료가 왔을 때만, 밤이면 기억을 고치지 않음. 지역 이름은 지어낸 것."""

import copy
import json

import pytest

from jobs import signal_alert as A


def sig(turn="하락 전환", word="주의", on=1, week=("2026-12-14", "2026-12-14"), hot=("보통", 9.1), rate=("보통", 4.98), trig=False, reg="R1"):
    base = {"trig": trig, "hot": {"word": hot[0], "v": hot[1]}, "rate": {"word": rate[0], "v": rate[1]}, "week": list(week)}
    return [{"key": "seoul", "reg": "seoul", "name": "서울", "turn": "하락 전환", "word": "주의", "on": 1, "rows": [["서울 내림세", "3주째", True]], **base},
            {"key": "R1", "reg": reg, "name": "가<나", "turn": turn, "word": word, "on": on, "rows": [["가 내림세", "4주째", on > 0], ["KB 강남", "96→94", on > 1], ["가 전세", "내림 없음", False]], **base}]


def run(old_sig, new_sig):
    old = A.snapshot(old_sig, None)
    new = A.snapshot(new_sig, old)
    return A.message(new_sig, old, new), old, new


NEXT = ("2026-12-21", "2026-12-14")


def test_first_run_lists_current_state():
    s = sig()
    text, n = A.message(s, None, A.snapshot(s, None), "https://x")
    assert n == 0 and "시작" in text and "과열신호 <b>보통</b>" in text and "가&lt;나 하락 전환 <b>주의</b> (1/3)" in text and text.endswith("https://x")


def test_silent_when_only_count_or_nothing_changes():
    assert run(sig(), sig())[0] == (None, 0)
    assert run(sig(), sig(week=NEXT, on=2))[0] == (None, 0)          # 단계는 그대로, 켜진 수만


def test_level_up_and_down():
    (text, n), _, _ = run(sig(), sig(word="경고", on=2, week=NEXT, trig=True))
    assert n == 1 and "⚠️ <b>가&lt;나 하락 전환</b> 주의 → <b>경고</b> (2/3)" in text
    assert "가 내림세 4주째 · KB 강남 96→94 · 주담대 1년 +0.5%p 넘음" in text and "가 전세" not in text and "12.21" in text
    assert "✅" in run(sig(word="경고", on=3), sig(word="조용", on=0, week=NEXT))[0][0]


def test_daily_flicker_waits_for_new_week():
    (text, n), old, new = run(sig(turn="반등 전환", word="아직", on=0), sig(turn="반등 전환", word="조짐", on=1))
    assert (text, n) == (None, 0) and new == old                     # 같은 주 자료면 급매가 흔들려도 그대로
    assert run(sig(turn="반등 전환", word="아직", on=0), sig(turn="반등 전환", word="조짐", on=1, week=NEXT))[0][1] == 1


def test_side_switch_hot_and_rate():
    (text, n), _, _ = run(sig(word="경고", on=3), sig(turn="반등 전환", word="아직", on=0, week=NEXT, hot=("주의", 12.0), rate=("부담", 5.02)))
    assert n == 3 and "마이너스로 바뀜" in text and "반등 신호를 봐요: <b>아직</b> 0/3 · 켜진 것 없음" in text
    assert "보통 → <b>주의</b>" in text and "9.1% → 12.0%" in text and "보통 → <b>부담</b>" in text and "4.98% → 5.02%" in text


def test_missing_data_keeps_memory_and_new_region_is_quiet():
    (text, n), old, new = run(sig(), sig(reg="seoul", word="경고", week=NEXT, hot=(None, None)))   # 지수가 없어 서울로 대신 보임
    assert (text, n) == (None, 0) and new["turn"]["R1"] == old["turn"]["R1"] and new["hot"] == old["hot"]
    assert run(sig()[:1], sig(week=NEXT))[0] == (None, 0)            # 지역을 새로 고르면 기억만


@pytest.mark.parametrize("got,saved", [("sent", 1), ("quiet", 0), ("no_chat", 0)])
def test_main_saves_only_after_sent_and_logs_no_names(monkeypatch, capsys, got, saved):
    old = A.snapshot(sig(), None)

    class Db:
        sql: list = []

        def query(self, s):
            self.sql.append(s)
    db = Db()
    db.sql = []
    monkeypatch.setattr(A, "connect", lambda b: db)
    monkeypatch.setattr(A, "_get", lambda d, k: copy.deepcopy(old) if k == A.SEEN else "https://x")
    monkeypatch.setattr(A, "read_screen", lambda d, f: sig(word="경고", on=3, week=NEXT))
    monkeypatch.setattr(A.T, "send", lambda d, t: got)
    assert A.main(["--dir", "x"]) == 0 and len(db.sql) == saved
    o = capsys.readouterr()
    assert "가<나" not in o.out + o.err and "R1" not in o.out + o.err and "바뀐 것 1개" in o.out


def test_dry_refused_in_actions_and_reader_failure_is_loud(monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert A.main(["--dir", "x", "--dry"]) == 1
    monkeypatch.setattr(A, "connect", lambda b: None)
    monkeypatch.setattr(A, "_get", lambda d, k: None)

    class R:
        returncode = 1
    monkeypatch.setattr(A.subprocess, "run", lambda *a, **k: R())
    with pytest.raises(A.ReadError):
        A.read_screen(None, "x", run=A.subprocess.run)
