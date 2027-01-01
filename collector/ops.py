"""자동 작업(GitHub Actions) 실패 모으기 — jobs/notify.py daily 가 텔레그램 한 줄씩(2026-10-27 사용자 요청).

Actions 안에서만: GITHUB_TOKEN(github.token, actions: read)·GITHUB_REPOSITORY·GITHUB_REF_NAME(기본 브랜치).
기본 브랜치에서 돈 실패와 시간 초과만(작업 브랜치 시험 실행 제외). 실패한 단계 이름까지. 지난번 알린 때(user_state 'ops_seen') 뒤 것만.
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "https://api.github.com"
# 사용자에게 보이는 이름. IMPORTANT = 화면·알림·기록이 멈추는 작업(⚠️), 나머지는 다음 실행에 다시 하는 보조 작업(▫️)
LABEL = {"daily-snapshot": "실거래 수집", "morning": "새벽 수집(분양권·건축물대장·K-apt)", "site": "사이트 배포", "notify": "텔레그램 알림", "backup": "개인 기록 백업", "rights": "분양권·입주권 수집",
         "redev": "정비구역", "policy_news": "정책 발표 감지", "rone": "부동산원 지수", "presale": "청약·입주 예정", "kapt": "K-apt 단지 정보",
         "geo": "단지 좌표", "drive": "출퇴근 차 시간", "bldg": "건축물대장", "infra": "생활 인프라", "searchtrend": "검색량",
         "lifezone": "생활권", "deal-archive": "거래 보관", "auction": "경매", "b5-history": "B5 이력", "retry": "1시간 뒤 다시 받기", "maint": "DB 정리", "backfill": "과거 자료 채우기"}
DOWN_STEP = "상대 서버 무응답"   # daily.yml·geo.yml 의 마지막 단계 이름: 이 단계가 돌았으면 코드가 아니라 상대 서버 탓
IMPORTANT = {"daily-snapshot", "site", "notify", "backup", "rights", "morning"}


class OpsError(RuntimeError):
    pass


def _get(path: str, token: str, opener=urllib.request.urlopen) -> dict:
    req = urllib.request.Request(API + path, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                                     "User-Agent": "house-check"})
    try:
        with opener(req, timeout=30) as r:
            return json.load(r)
    except Exception as e:  # noqa: BLE001 - 알림 본문은 보내야 하므로 여기서 멈추지 않는다
        raise OpsError(f"{type(e).__name__}: {e}") from None


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def limits(folder: Path = Path(__file__).resolve().parents[1] / ".github/workflows") -> dict[str, int]:
    """작업 이름 → 시간 제한(분). job 이 여럿이면 가장 짧은 것."""
    out = {}
    for f in folder.glob("*.yml"):
        s = f.read_text(encoding="utf-8")
        name, mins = re.search(r"^name:\s*(\S+)", s, re.M), re.findall(r"^\s+timeout-minutes:\s*(\d+)", s, re.M)
        if name and mins:
            out[name[1]] = min(map(int, mins))
    return out


def timed_out(run: dict, jobs: list[dict], limit: dict[str, int]) -> str | None:
    """'취소'로 끝난 실행이 시간 제한에 걸린 것이면 멈춘 단계 이름, 아니면(스스로·사람이 취소) None.
    GitHub 는 시간 초과를 cancelled 로 적는다(2026-12-24·25 rone 이 2시간에 끊겼는데 알림이 없었음)."""
    mins = limit.get(run.get("name", ""))
    for job in jobs:
        if not mins or job.get("conclusion") != "cancelled" or not job.get("started_at") or not job.get("completed_at"):
            continue
        if _t(job["completed_at"]) - _t(job["started_at"]) >= timedelta(minutes=mins - 0.5):
            return next((s["name"] for s in job.get("steps", []) if s.get("conclusion") == "cancelled"), "") + " · 시간 초과"
    return None


def failures(since: datetime, opener=urllib.request.urlopen) -> list[dict] | None:
    """since 뒤 기본 브랜치에서 실패한 실행 [{name, label, important, at, step, url}]. Actions 밖이면 None."""
    token, repo, branch = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_REF_NAME")
    if not (token and repo and branch):
        return None
    q = urllib.parse.urlencode({"status": "failure", "branch": branch, "created": ">" + since.strftime("%Y-%m-%dT%H:%M:%SZ"), "per_page": 50})
    # 2026-12-17 사용자 '오늘도 오류 메시지': 전날 고치면서 다시 돌려 성공한 정비구역 실패가 다음 날 알림에 나옴 →
    #   같은 작업이 실패 뒤에 성공했으면(이미 해결) 빼고, 아직 안 풀린 실패만 알린다
    ok: dict[str, datetime] = {}
    try:
        qs = urllib.parse.urlencode({"status": "success", "branch": branch, "created": ">" + since.strftime("%Y-%m-%dT%H:%M:%SZ"), "per_page": 100})
        for run in _get(f"/repos/{repo}/actions/runs?{qs}", token, opener).get("workflow_runs", []):
            t = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
            ok[run.get("name", "")] = max(ok.get(run.get("name", ""), t), t)
    except OpsError:
        pass   # 성공 목록을 못 받으면 실패를 다 알린다(놓치는 것보다 낫다)
    out = []
    for run in _get(f"/repos/{repo}/actions/runs?{q}", token, opener).get("workflow_runs", []):
        if run.get("name", "") in ok and ok[run.get("name", "")] > datetime.fromisoformat(run["created_at"].replace("Z", "+00:00")):
            continue
        step = ""
        try:
            for job in _get(f"/repos/{repo}/actions/runs/{run['id']}/jobs", token, opener).get("jobs", []):
                bad = [s["name"] for s in job.get("steps", []) if s.get("conclusion") == "failure"]
                if bad:
                    down = any(s["name"] == DOWN_STEP and s.get("conclusion") in ("success", "failure") for s in job.get("steps", []))
                    step = DOWN_STEP if down else bad[0]
                    break
        except OpsError:
            pass
        name = run.get("name", "")
        out.append({"name": name, "label": LABEL.get("retry" if name.startswith("retry ") else name, name), "important": name in IMPORTANT, "step": step,
                    "at": datetime.fromisoformat(run["created_at"].replace("Z", "+00:00")), "url": run.get("html_url", "")})
    # 시간 초과: 취소 목록에서 오래 돈 것만. 못 받으면 실패 목록만 알린다
    try:
        limit = limits()
        qc = urllib.parse.urlencode({"status": "cancelled", "branch": branch, "created": ">" + since.strftime("%Y-%m-%dT%H:%M:%SZ"), "per_page": 100})
        for run in _get(f"/repos/{repo}/actions/runs?{qc}", token, opener).get("workflow_runs", []):
            name, at = run.get("name", ""), _t(run["created_at"])
            if (name in ok and ok[name] > at) or not limit.get(name) or _t(run.get("updated_at") or run["created_at"]) - at < timedelta(minutes=limit[name] - 0.5):
                continue
            step = timed_out(run, _get(f"/repos/{repo}/actions/runs/{run['id']}/jobs", token, opener).get("jobs", []), limit)
            if step is not None:
                out.append({"name": name, "label": LABEL.get(name, name), "important": name in IMPORTANT, "step": step, "at": at, "url": run.get("html_url", "")})
    except OpsError:
        pass
    # 2026-12-30: 이미 다시 받는 중이면 표시(retry_at) → 알림은 그 결과가 실패일 때만(jobs/notify.ops_lines)
    try:
        for st in ("in_progress", "queued") if out else ():
            qp = urllib.parse.urlencode({"status": st, "branch": branch, "per_page": 50})
            for run in _get(f"/repos/{repo}/actions/runs?{qp}", token, opener).get("workflow_runs", []):
                # 2027-01-01: 1시간 기다리는 중(retry.yml)인 것도 다시 받는 중으로 본다. 어떤 작업인지는 실행 이름 'retry <작업>'
                # (run-name 을 쓰면 API 의 name 에도 그 이름이 온다 — 2027-01-01 실제 실행으로 확인)
                name = (run.get("name") or "").removeprefix("retry ")
                for r in out:
                    if r["name"] == name and _t(run["created_at"]) > r["at"]:
                        r["retry_at"] = min(r.get("retry_at") or _t(run["created_at"]), _t(run["created_at"]))
    except OpsError:
        pass   # 모르면 그대로 알린다
    return sorted(out, key=lambda r: r["at"])


def default_since(now: datetime | None = None) -> datetime:
    return (now or datetime.now(timezone.utc)) - timedelta(days=1)
