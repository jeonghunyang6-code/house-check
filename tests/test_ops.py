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


def test_retry_in_progress_waits_for_result(monkeypatch):
    """2026-12-30: 새벽 수집은 매일 수집이 끝나며 다시 받는 중, 좌표는 두 번 실패 → 좌표 한 줄만 알리고, 저장 시각은 다시 받기 시작 직전(그 결과가 실패면 다음에 알림)."""
    from jobs import notify as N
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_REF_NAME", "main")
    bad = [{"id": 1, "name": "geo", "created_at": "2026-12-29T13:44:00Z"}, {"id": 2, "name": "geo", "created_at": "2026-12-30T00:42:00Z"},
           {"id": 3, "name": "morning", "created_at": "2026-12-30T00:43:00Z"}]
    going = [{"id": 4, "name": "morning", "created_at": "2026-12-30T02:39:00Z"}]

    def opener(req, timeout=30):
        u = req.full_url
        rows = bad if "status=failure" in u else going if "status=in_progress" in u else []
        return io.BytesIO(json.dumps({"jobs": []} if "/jobs" in u else {"workflow_runs": rows}).encode())
    real = ops.failures
    monkeypatch.setattr(ops, "failures", lambda since: real(since, opener))
    monkeypatch.setattr(N, "select", lambda db, q: [{"v": "2026-12-29T03:55:00+00:00"}])
    lines, at = N.ops_lines(None)
    assert len(lines) == 2 and "1건" in lines[0] and "단지 좌표" in lines[1] and "2번" in lines[1]
    assert at.startswith("2026-12-30T02:38:59")
    going.clear()                                    # 다시 받는 중이 아니면 그대로 알림
    lines, at = N.ops_lines(None)
    assert len(lines) == 3 and "2건" in lines[0] and not at.startswith("2026-12-30T02:38")


def test_outage_waits_for_retry_then_says_nothing_to_fix(monkeypatch):
    """2027-01-01: 상대 서버 무응답이면 1시간 뒤 다시 받기(retry.yml)가 도는 동안 알리지 않고, 그것도 실패하면 '고칠 것 없음'으로 알린다."""
    from jobs import notify as N
    for k, v in (("GITHUB_TOKEN", "t"), ("GITHUB_REPOSITORY", "o/r"), ("GITHUB_REF_NAME", "main")):
        monkeypatch.setenv(k, v)
    bad = [{"id": 1, "name": "geo", "created_at": "2027-01-01T00:42:00Z"}, {"id": 2, "name": "daily-snapshot", "created_at": "2027-01-01T01:41:00Z"}]
    going = [{"id": 3, "name": "retry", "display_title": "retry geo", "created_at": "2027-01-01T00:57:30Z"},
             {"id": 4, "name": "retry", "display_title": "retry daily-snapshot", "created_at": "2027-01-01T02:42:00Z"}]
    steps = [{"name": "수집", "conclusion": "failure"}, {"name": ops.DOWN_STEP, "conclusion": "success"}]

    def opener(req, timeout=30):
        u = req.full_url
        rows = bad if "status=failure" in u else going if "status=in_progress" in u else []
        return io.BytesIO(json.dumps({"jobs": [{"steps": steps}]} if "/jobs" in u else {"workflow_runs": rows}).encode())
    real = ops.failures
    monkeypatch.setattr(ops, "failures", lambda since: real(since, opener))
    monkeypatch.setattr(N, "select", lambda db, q: [{"v": "2026-12-31T02:21:00+00:00"}])
    lines, at = N.ops_lines(None)
    assert lines == [] and at.startswith("2027-01-01T00:57:29")      # 다음 알림은 다시 받은 결과부터 본다
    going.clear()
    lines, _ = N.ops_lines(None)
    assert "2건" in lines[0] and "실패 확인" not in lines[0] and all(ops.DOWN_STEP in x for x in lines[1:3]) and "고칠 것은 없어요" in lines[3]
    steps[1]["conclusion"] = "skipped"                               # 다른 까닭의 실패면 전처럼
    lines, _ = N.ops_lines(None)
    assert "실패 확인" in lines[0] and "수집" in lines[1] and len(lines) == 3


def test_retry_workflow_matches_callers():
    from pathlib import Path
    w = Path(__file__).resolve().parents[1] / ".github/workflows"
    r = (w / "retry.yml").read_text(encoding="utf-8")
    assert "run-name: retry ${{ inputs.target }}" in r
    for f, name in (("daily.yml", "daily-snapshot"), ("geo.yml", "geo")):
        s = (w / f).read_text(encoding="utf-8")
        assert f"name: {name}\n" in s and f"inputs[target]={name}" in s and f"{name}) f={f}" in r
        assert f"- name: {ops.DOWN_STEP}\n" in s and "HC_DOWN_SEEN:" in s and "github.event_name == 'schedule'" in s and "      retry:\n" in s
