"""관심·대장 단지의 매물 수·최저·최고 호가를 자동으로 (collector/richgo.py → user_state 'v2-ask'). richgo.yml 이 주 2회.

    python -m jobs.richgo_ask            # 받아서 저장
    python -m jobs.richgo_ask --dry      # 저장 없이 개수만

대상 = 웹에서 ♡ 한 단지(v2-watch2) + 직접 저장하던 단지(v2-naver) + 흐름 칸 대장(collector/flow.py GROUPS).
저장 {"m": {단지: [리치고 id, 찾아본 날]}, "s": {단지: {기준일: [[전용 하한, 상한, 매물 수, 최저, 최고]]}}} — 'v2-' 라 비밀 문구를 아는 화면만 읽는다.
직접 저장한 호가(v2-naver)는 건드리지 않는다. 층·동은 안 준다. 로그에는 개수만(단지 이름은 비공개).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from collector.db import Db, DbError, connect, lit, select
from collector.richgo import Client, Stop, find, rows

KEY = "v2-ask"
KEEP_DAYS = 400
DAILY_DAYS = 60   # 두 달까지는 받은 날마다, 그 전은 달마다 마지막 한 번(휴대폰이 화면을 열 때마다 통째로 받으므로 작게)
RETRY_DAYS = 30   # 못 찾은 단지는 한 달 뒤 다시 찾아봄
MAX = 60          # 한 번에 볼 단지 수(대량 수집 금지 조건 — 늘리지 말 것)


def _get(db: Db, k: str, default):
    got = select(db, f"SELECT v FROM user_state WHERE k = {lit(k)}")
    v = got[0]["v"] if got else None
    return (json.loads(v) if isinstance(v, str) else v) or default


def targets(db: Db) -> list[dict]:
    from collector.flow import GROUPS
    seqs = list(dict.fromkeys([*_get(db, "v2-watch2", []), *(g[5][0] for g in GROUPS), *_get(db, "v2-naver", {})]))[:MAX]
    if not seqs:
        return []
    got = {r["apt_seq"]: r for r in select(db, "SELECT c.apt_seq, c.apt_name, c.umd_name, c.jibun, c.road_addr, k.kapt_name FROM complexes c "
                                              "LEFT JOIN kapt_complexes k USING (kapt_code) WHERE c.apt_seq IN (" + ", ".join(lit(s) for s in seqs) + ")")}
    return [got[s] for s in seqs if s in got]


def run(cs: list[dict], state: dict, cl: Client, today: date) -> dict:
    """state 를 고치고 개수를 돌려준다. 중간에 막히면 그때까지 받은 것만."""
    m, s = state.setdefault("m", {}), state.setdefault("s", {})
    out = {"all": len(cs), "ok": 0, "no": 0, "stop": None}
    try:
        for c in cs:
            q = c["apt_seq"]
            i, tried = m.get(q) or [None, None]
            if i:
                o = cl.overview(i)
            elif tried and (today - date.fromisoformat(tried)).days < RETRY_DAYS:
                out["no"] += 1
                continue
            else:
                hit = find(cl, c)
                m[q] = [hit[0] if hit else None, today.isoformat()]
                if not hit:
                    out["no"] += 1
                    continue
                o = hit[1]
            got = rows(o)
            if got:
                s.setdefault(q, {}).update(got)
                out["ok"] += 1
    except Stop as e:
        out["stop"] = str(e)
    for q in list(s):
        s[q] = prune(s[q], today)
    return out


def prune(v: dict, today: date) -> dict:
    old, near = (today - timedelta(days=KEEP_DAYS)).isoformat(), (today - timedelta(days=DAILY_DAYS)).isoformat()
    last = {d[:7]: d for d in sorted(v)}   # 달마다 마지막 날
    return {d: v[d] for d in sorted(v) if d >= near or (d >= old and last[d[:7]] == d)}


def pick(rs: list[list], ag: int) -> tuple[int, int, int] | None:
    """그 면적(전용 정수 ±1㎡)만의 (매물 수, 최저, 최고). 다른 면적과 섞인 칸이 걸리면 None — 화면 autoPick 과 같은 규칙."""
    on = [r for r in rs if int(r[1]) >= ag - 1 and int(r[0]) <= ag + 1]
    if not on or any(int(r[0]) < ag - 1 or int(r[1]) > ag + 1 for r in on):
        return None
    return sum(r[2] for r in on), min(r[3] for r in on), max(r[4] for r in on)


def series(state: dict, seq: str, ag: int) -> list[tuple]:
    """[(날, 매물 수, 최저, 최고)] 오래된 순."""
    v = (state.get("s") or {}).get(seq) or {}
    return [(d, *p) for d in sorted(v) if (p := pick(v[d], ag))]


def last_auto(state: dict, seq: str) -> str | None:
    """이 단지를 자동으로 마지막에 받은 날(호가 저장 알림이 씀)."""
    return max((state.get("s") or {}).get(seq) or {}, default=None)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    db = connect()
    state = _get(db, KEY, {})
    cl = Client()
    r = run(targets(db), state, cl, datetime.now(ZoneInfo("Asia/Seoul")).date())
    print(f"자동 호가: {r['all']}곳 중 받음 {r['ok']} · 못 찾음 {r['no']} · 호출 {cl.calls}번" + (f" · 멈춤({r['stop']})" if r["stop"] else ""))
    if r["ok"] and not a.dry:
        db.query(f"INSERT INTO user_state (k, v) VALUES ({lit(KEY)}, {lit(json.dumps(state, ensure_ascii=False))}::jsonb) "
                 "ON CONFLICT (k) DO UPDATE SET v = EXCLUDED.v, updated_at = now();")
    return 1 if r["stop"] or not r["ok"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except DbError as e:
        print(f"DB 오류: {type(e).__name__}")
        sys.exit(1)
