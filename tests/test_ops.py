import io
import json
from datetime import datetime, timezone

from collector import ops


def test_failures(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_REF_NAME", "main")
    seen = []

    def opener(req, timeout=30):
        seen.append(req.full_url)
        if "/jobs" in req.full_url:
            body = {"jobs": [{"steps": [{"name": "체크아웃", "conclusion": "success"}, {"name": "화면 만들기", "conclusion": "failure"}]}]}
        else:
            body = {"workflow_runs": [{"id": 7, "name": "site", "created_at": "2026-10-27T01:00:00Z", "html_url": "u"},
                                      {"id": 8, "name": "geo", "created_at": "2026-10-26T23:09:55Z", "html_url": "u2"}]}
        return io.BytesIO(json.dumps(body).encode())

    out = ops.failures(datetime(2026, 10, 26, tzinfo=timezone.utc), opener)
    assert [r["label"] for r in out] == ["단지 좌표", "사이트 배포"] and out[1]["important"] and not out[0]["important"]
    assert out[1]["step"] == "화면 만들기" and any("branch=main" in u and "status=failure" in u for u in seen)


def test_outside_actions(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert ops.failures(datetime(2026, 10, 26, tzinfo=timezone.utc)) is None


def test_failures_resolved_later(monkeypatch):
    """실패 뒤 같은 작업이 성공했으면 빼고(2026-12-17), 성공이 더 이르면 남김. 성공 목록을 못 받으면 다 알림."""
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_REF_NAME", "main")
    bad = [{"id": 1, "name": "redev", "created_at": "2026-12-16T13:09:44Z", "html_url": "u"},
           {"id": 2, "name": "morning", "created_at": "2026-12-16T05:00:00Z", "html_url": "u"}]
    good = [{"id": 3, "name": "redev", "created_at": "2026-12-16T13:14:00Z"}, {"id": 4, "name": "morning", "created_at": "2026-12-16T04:00:00Z"}]
    fail_ok = [False]

    def opener(req, timeout=30):
        if "/jobs" in req.full_url:
            return io.BytesIO(b'{"jobs": []}')
        if "status=success" in req.full_url:
            if fail_ok[0]:
                raise OSError("down")
            return io.BytesIO(json.dumps({"workflow_runs": good}).encode())
        return io.BytesIO(json.dumps({"workflow_runs": bad}).encode())

    since = datetime(2026, 12, 16, tzinfo=timezone.utc)
    assert [r["name"] for r in ops.failures(since, opener)] == ["morning"]
    fail_ok[0] = True
    assert [r["name"] for r in ops.failures(since, opener)] == ["morning", "redev"]


def test_timed_out(monkeypatch):
    """2026-12-24·25 재현: rone 이 2시간 제한에 끊김(GitHub 는 cancelled) → 알림. 스스로 취소한 수집·새 배포에 밀린 site 는 뺌."""
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_REF_NAME", "main")
    runs = [{"id": 1, "name": "rone", "created_at": "2026-12-25T15:59:00Z", "updated_at": "2026-12-25T17:59:30Z", "html_url": "u"},
            {"id": 2, "name": "daily-snapshot", "created_at": "2026-12-25T17:43:00Z", "updated_at": "2026-12-25T17:43:40Z", "html_url": "u"},
            {"id": 3, "name": "site", "created_at": "2026-12-26T02:01:00Z", "updated_at": "2026-12-26T02:11:00Z", "html_url": "u"},
            {"id": 4, "name": "drive", "created_at": "2026-12-25T10:00:00Z", "updated_at": "2026-12-25T13:00:00Z", "html_url": "u"}]   # 오래 기다렸다가 취소
    jobs = {1: ("2026-12-25T15:59:10Z", "2026-12-25T17:59:22Z"), 4: ("2026-12-25T12:58:00Z", "2026-12-25T13:00:00Z")}

    def opener(req, timeout=30):
        u = req.full_url
        if "/jobs" in u:
            a, b = jobs[int(u.split("/runs/")[1].split("/")[0])]
            body = {"jobs": [{"conclusion": "cancelled", "started_at": a, "completed_at": b,
                              "steps": [{"name": "체크아웃", "conclusion": "success"}, {"name": "실행", "conclusion": "cancelled"}]}]}
        else:
            body = {"workflow_runs": runs if "status=cancelled" in u else []}
        return io.BytesIO(json.dumps(body).encode())

    out = ops.failures(datetime(2026, 12, 25, tzinfo=timezone.utc), opener)
    assert [(r["name"], r["step"]) for r in out] == [("rone", "실행 · 시간 초과")]
    lim = ops.limits()
    assert lim["rone"] == 120 and lim["site"] == 30 and lim["daily-snapshot"] == 120
