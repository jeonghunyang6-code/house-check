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
