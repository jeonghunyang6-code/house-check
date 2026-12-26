"""Supabase(Postgres) 접근. 추가 패키지 없이 두 경로를 쓴다 (docs/HANDOFF.md 0절).

- api : Supabase 관리 API `POST /v1/projects/{ref}/database/query` (HTTPS).
        클라우드 세션은 5432·6543 포트가 막혀 이 경로만 된다. SUPABASE_ACCESS_TOKEN + DATABASE_URL(ref 추출용).
- psql: `psql "$DATABASE_URL"` 하위 프로세스. GitHub Actions 러너용 (러너에서의 접속은 미검증).

SQL은 문자열로 만든다(관리 API에 파라미터 바인딩이 있는지 확인하지 못함). 값은 반드시 lit()로 감싼다.
토큰·DATABASE_URL 값은 예외 메시지와 로그에 싣지 않는다.
"""

from __future__ import annotations

import atexit
import json
import os
import queue
import re
import secrets
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from datetime import date
from typing import Protocol


class DbError(RuntimeError):
    pass


# 2026-12-26 Supabase 전송량(무료 한 달 5.5GB) 초과: 작업마다 DB 에서 받은 양을 끝에 한 줄 남긴다(크기만). 어느 작업이 큰지 Actions 로그로 비교
_got = [0]


@atexit.register
def _report() -> None:
    if _got[0] >= 1e5:
        print(f"[db] 받은 양 {_got[0] / 1e6:.1f}MB", file=sys.stderr)


def lit(v: object) -> str:
    """Python 값 → SQL 리터럴. standard_conforming_strings=on(Postgres 기본) 전제."""
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            raise ValueError("non-finite float")
        return repr(v)
    if isinstance(v, date):
        return f"'{v.isoformat()}'::date"
    if isinstance(v, str):
        if "\x00" in v:
            raise ValueError("NUL in string")
        return "'" + v.replace("'", "''") + "'"
    raise TypeError(f"unsupported type {type(v).__name__}")


class Db(Protocol):
    def query(self, sql: str) -> list[dict]:
        """SQL(여러 문장 가능)을 실행하고 마지막 문장의 결과 행을 돌려준다."""


def project_ref(database_url: str) -> str:
    m = re.match(r"postgres(?:ql)?://postgres\.([a-z0-9]{20})[:@]", database_url)
    if not m:
        raise DbError("DATABASE_URL 에서 프로젝트 ref 를 찾지 못함 (형식: postgresql://postgres.<ref>:...)")
    return m.group(1)


class ApiDb:
    def __init__(self, token: str, ref: str, timeout: int = 120):
        self._token, self._url, self._timeout = token, f"https://api.supabase.com/v1/projects/{ref}/database/query", timeout

    def query(self, sql: str) -> list[dict]:
        req = urllib.request.Request(
            self._url,
            data=json.dumps({"query": sql}).encode(),
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                body = r.read() or b"[]"
                _got[0] += len(body)
                return json.loads(body)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:500]
            raise DbError(f"HTTP {e.code}: {body}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            raise DbError(f"connection failed: {type(e).__name__}") from None


# 2026-12-16: 정비구역 작업이 'max clients reached in session mode'(Supabase 풀러 접속 15개 한도)로 실패.
# 접속 단계에서 난 오류라 문장은 실행되지 않았으므로 잠시 뒤 다시 접속한다(문장 실행 뒤 오류는 다시 하지 않음).
POOL_FULL = ("EMAXCONNSESSION", "max clients reached")
POOL_WAIT = (5, 15, 30, 60)   # 🔧 초


def _pool_full(e: Exception) -> bool:
    return any(k in str(e) for k in POOL_FULL)


class PsqlDb:
    """행이 필요한 SELECT 는 select() 로 감싸 JSON 한 줄로 받는다. 행이 없는 문장(DDL·DML)은 []."""

    def __init__(self, database_url: str, timeout: int = 300, sleep=None):
        import time
        self._url, self._timeout, self._sleep = database_url, timeout, sleep or time.sleep

    def query(self, sql: str) -> list[dict]:
        for w in (*POOL_WAIT, None):
            try:
                return self._query(sql)
            except DbError as e:
                if w is None or not _pool_full(e):
                    raise
                print(f"  DB 접속 한도 꽉 참 → {w}초 뒤 다시", flush=True)
                self._sleep(w)
        raise AssertionError("unreachable")

    def _query(self, sql: str) -> list[dict]:
        p = subprocess.run(
            ["psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1", "-d", self._url],
            input=sql, capture_output=True, text=True, timeout=self._timeout,
        )
        if p.returncode != 0:
            raise DbError(f"psql exit {p.returncode}: {p.stderr.strip()[:500]}")
        _got[0] += len(p.stdout.encode())
        lines = [ln for ln in p.stdout.splitlines() if ln.strip()]
        if not lines:
            return []
        try:
            out = json.loads(lines[-1])
        except json.JSONDecodeError:
            raise DbError("psql 출력의 마지막 줄이 JSON 이 아님 (select() 로 감쌌는지 확인)") from None
        if not isinstance(out, list):
            raise DbError("psql 출력이 JSON 배열이 아님")
        return out


class PsqlSession(PsqlDb):
    """psql 하나를 열어 두고 계속 쓴다(2026-12-05: 러너(미국) → DB(서울) 새 접속이 칸마다 3~4번, 하루 수집 80분 중 큰 몫).
    문장 처리·출력은 PsqlDb 와 같다(psql 이 문장을 나눠 autocommit 으로 보냄). 문장 끝에 ';' 와 표시 줄을 붙여 결과 끝을 안다.
    오류가 나면 psql 이 끝나므로(ON_ERROR_STOP) 열린 트랜잭션은 되돌려지고, 다음 query 때 새로 연다."""

    def __init__(self, database_url: str, timeout: int = 300, sleep=None):
        super().__init__(database_url, timeout, sleep)
        self._p: subprocess.Popen | None = None
        self._out: queue.Queue = queue.Queue()
        self._err: list[str] = []

    def _start(self) -> None:
        self._p = subprocess.Popen(["psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1", "-d", self._url],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
        self._out, self._err = queue.Queue(), []
        out, err, p = self._out, self._err, self._p

        def pump_out():
            for ln in p.stdout:
                out.put(ln)
            out.put(None)

        def pump_err():
            for ln in p.stderr:
                err.append(ln)
        threading.Thread(target=pump_out, daemon=True).start()
        threading.Thread(target=pump_err, daemon=True).start()

    def _query(self, sql: str) -> list[dict]:
        if self._p is None or self._p.poll() is not None:
            self._start()
        end = f"__hc_end_{secrets.token_hex(8)}__"
        try:
            self._p.stdin.write(f"{sql}\n;\n\\echo {end}\n")
            self._p.stdin.flush()
        except (BrokenPipeError, OSError):
            pass   # 아래에서 끝난 것을 보고 오류로
        lines: list[str] = []
        while True:
            try:
                ln = self._out.get(timeout=self._timeout)
            except queue.Empty:
                self.close()
                raise DbError(f"psql 응답 없음 {self._timeout}s") from None
            if ln is None:   # psql 이 끝남 = 오류
                p, self._p = self._p, None
                p.wait()
                raise DbError(f"psql exit {p.returncode}: {''.join(self._err).strip()[:500]}")
            if ln.rstrip("\n") == end:
                break
            _got[0] += len(ln.encode())
            if ln.strip():
                lines.append(ln.rstrip("\n"))
        if not lines:
            return []
        try:
            out = json.loads(lines[-1])
        except json.JSONDecodeError:
            raise DbError("psql 출력의 마지막 줄이 JSON 이 아님 (select() 로 감쌌는지 확인)") from None
        if not isinstance(out, list):
            raise DbError("psql 출력이 JSON 배열이 아님")
        return out

    def close(self) -> None:
        p, self._p = self._p, None
        if p and p.poll() is None:
            try:
                p.stdin.close()
                p.wait(timeout=10)
            except Exception:
                p.kill()


def rows_json(select_sql: str) -> str:
    """psql 로 받는 SELECT 를 JSON 한 줄 [[칸 이름…], [[값…], …]] 로 감싼다. 풀기는 unpack().
    2026-12-26: 전엔 [{이름: 값}, …] 이라 줄마다 이름이 되풀이돼 받는 양의 대부분이었다(사이트 한 번 68MB, 하루 여러 번 → Supabase 한 달 한도 초과).
    jsonb 는 같은 칸이면 모든 줄의 이름 순서가 같다 → 이름은 첫 줄에서 한 번만."""
    return ("WITH hc_t AS MATERIALIZED (SELECT to_jsonb(hc_r) AS o FROM (" + select_sql + "\n) hc_r) "
            "SELECT jsonb_build_array((SELECT jsonb_agg(k) FROM (SELECT jsonb_object_keys(o) AS k FROM (SELECT o FROM hc_t LIMIT 1) a) b), "
            "(SELECT jsonb_agg(jsonb_path_query_array(o, 'strict $.*')) FROM hc_t))::text AS j")


def unpack(got: list) -> list[dict]:
    if not got or not got[1]:
        return []
    keys, rows = got
    if any(len(r) != len(keys) for r in rows):   # 이름과 값 수가 다르면 값이 밀린 것 → 조용히 넘기지 않음
        raise DbError("psql 결과의 칸 수가 이름 수와 다름")
    return [dict(zip(keys, r)) for r in rows]


def select(db: Db, select_sql: str) -> list[dict]:
    if isinstance(db, PsqlDb):
        return unpack(db.query(rows_json(select_sql) + ";"))
    return db.query(select_sql)


def connect(backend: str | None = None, keep: bool = False) -> Db:
    """backend: 'api' | 'psql' | None(HC_DB_BACKEND 환경 변수, 없으면 api). keep = psql 하나를 열어 두고 계속(PsqlSession)."""
    backend = backend or os.environ.get("HC_DB_BACKEND", "api")
    url = os.environ.get("DATABASE_URL", "")
    if backend == "psql":
        if not url:
            raise DbError("DATABASE_URL 이 설정되지 않음")
        return PsqlSession(url) if keep else PsqlDb(url)
    if backend == "api":
        token = os.environ.get("SUPABASE_ACCESS_TOKEN", "")
        if not token:
            raise DbError("SUPABASE_ACCESS_TOKEN 이 설정되지 않음")
        ref = os.environ.get("SUPABASE_PROJECT_REF") or project_ref(url)
        return ApiDb(token, ref)
    raise DbError(f"unknown backend {backend}")
