"""스냅샷 반영의 Postgres 판 (collector/snapshot.py 의 SQLite 판과 같은 diff_snapshot 을 쓴다).

(종류, 시군구, 계약월) 1칸마다: 저장된 키를 읽고 → 비교 → 변경을 트랜잭션 하나의 SQL 로 보낸다.
쓰는 쪽은 작업 하나뿐이라는 전제(동시 실행 없음)다. 매매(trade)와 전월세(rent)는 표·열만 다르다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Callable

from collector.db import Db, lit, select
from collector.regions import REGIONS
from collector.snapshot import Diff, Event, diff_snapshot, keyed
from collector.sources.molit import Deal, Rent

CHUNK = 500


@dataclass(frozen=True)
class Kind:
    name: str  # snapshot_runs.kind
    table: str
    events: str
    key: str
    columns: tuple[str, ...]  # key·region_code·contract_month·first/last_seen 을 뺀 데이터 열
    values: Callable[[object], tuple]
    has_cancel: bool


TRADE = Kind(
    "trade", "deals", "deal_events", "deal_key",
    ("apt_seq", "apt_name", "contract_date", "area_m2", "floor", "price_10k", "deal_type", "is_cancelled",
     "cancel_date", "rgst_date", "apt_dong"),
    lambda x: (x.apt_seq, x.apt_name, x.contract_date, x.area_m2, x.floor, x.price_10k, x.deal_type,
               x.is_cancelled, x.cancel_date, x.rgst_date, x.apt_dong or None),
    True,
)
RENT = Kind(
    "rent", "rents", "rent_events", "rent_key",
    ("apt_seq", "apt_name", "contract_date", "area_m2", "floor", "deposit_10k", "monthly_rent_10k",
     "contract_type", "used_renewal_right", "term_start", "term_end", "pre_deposit_10k", "pre_monthly_rent_10k"),
    lambda x: (x.apt_seq, x.apt_name, x.contract_date, x.area_m2, x.floor, x.deposit_10k, x.monthly_rent_10k,
               x.contract_type, x.used_renewal_right, x.term_start, x.term_end, x.pre_deposit_10k,
               x.pre_monthly_rent_10k),
    False,
)
KINDS = {"trade": TRADE, "rent": RENT}


def _chunks(xs: list, n: int = CHUNK):
    for i in range(0, len(xs), n):
        yield xs[i : i + n]


def load_known(db: Db, k: Kind, region_code: str, contract_month: str) -> dict[str, tuple[bool, bool]]:
    cancel = "is_cancelled" if k.has_cancel else "FALSE AS is_cancelled"
    rows = select(
        db,
        f"SELECT {k.key} AS key, {cancel}, disappeared FROM {k.table} "
        f"WHERE region_code = {lit(region_code)} AND contract_month = {lit(contract_month)}",
    )
    return {r["key"]: (bool(r["is_cancelled"]), bool(r["disappeared"])) for r in rows}


def build_sql(
    k: Kind, region_code: str, contract_month: str, n_rows: int, d: Diff, today: date, bootstrap: bool, extra: str = ""
) -> str:
    stmts: list[str] = ["BEGIN;"]
    first_seen = None if bootstrap else today
    cols = (k.key, "region_code", "contract_month") + k.columns + ("first_seen_date", "last_seen_date")
    ins = [
        "(" + ", ".join(lit(v) for v in (key, region_code, contract_month, *k.values(x), first_seen, today)) + ")"
        for key, x in d.inserts.items()
    ]
    for part in _chunks(ins):
        stmts.append(f"INSERT INTO {k.table} ({', '.join(cols)}) VALUES\n" + ",\n".join(part) + ";")
    # 다시 보인 행은 바뀐 것(사라졌다 돌아옴·등기일)만 고쳐 쓴다. 2026-11-19: 매일 매매 4.7만·전월세 6만 행을
    # last_seen_date 만 바꾸려고 통째로 다시 써서 DB 가 한 주 40MB 남짓 부풀었다(한도 500MB). last_seen_date 는 읽는 곳이 없고,
    # 언제 확인했는지는 snapshot_runs(칸마다 수집한 날)로 안다 → 이제 '처음 보이거나 다시 나타난·등기일 바뀐 날'.
    if k.has_cancel:
        # 동(apt_dong)은 등기 때 함께 채워진다(2026-12-06) → 등기일과 같이 고쳐 쓴다
        seen = [f"({lit(key)}, {lit(x.rgst_date)}, {lit(getattr(x, 'apt_dong', '') or None)}::text)" for key, x in d.seen_again.items()]
        for part in _chunks(seen):
            stmts.append(
                f"UPDATE {k.table} AS t SET last_seen_date = {lit(today)}, disappeared = FALSE, rgst_date = v.rgst::date, apt_dong = v.dong "
                "FROM (VALUES " + ", ".join(part) + f") AS v(k, rgst, dong) WHERE t.{k.key} = v.k "
                "AND (t.disappeared OR t.rgst_date IS DISTINCT FROM v.rgst::date OR t.apt_dong IS DISTINCT FROM v.dong);"
            )
        canc = [f"({lit(key)}, {lit(x.cancel_date)})" for key, x in d.newly_cancelled.items()]
        for part in _chunks(canc):
            stmts.append(
                f"UPDATE {k.table} AS t SET is_cancelled = TRUE, cancel_date = v.cd::date "
                "FROM (VALUES " + ", ".join(part) + f") AS v(k, cd) WHERE t.{k.key} = v.k;"
            )
    else:
        for part in _chunks(list(d.seen_again)):
            stmts.append(
                f"UPDATE {k.table} SET last_seen_date = {lit(today)}, disappeared = FALSE "
                f"WHERE disappeared AND {k.key} IN (" + ", ".join(lit(x) for x in part) + ");"
            )
    for part in _chunks(d.disappeared):
        stmts.append(f"UPDATE {k.table} SET disappeared = TRUE WHERE {k.key} IN (" + ", ".join(lit(x) for x in part) + ");")
    ev = [f"({lit(e.deal_key)}, {lit(e.event)}, {lit(e.event_date)})" for e in d.events]
    for part in _chunks(ev):
        stmts.append(f"INSERT INTO {k.events} ({k.key}, event, event_date) VALUES " + ", ".join(part) + ";")
    cnt = {e: sum(x.event == e for x in d.events) for e in ("registered", "cancelled", "disappeared")}
    stmts.append(
        "INSERT INTO snapshot_runs (kind, region_code, contract_month, run_date, n_deals, n_registered, n_cancelled, "
        f"n_disappeared, bootstrap) VALUES ({lit(k.name)}, {lit(region_code)}, {lit(contract_month)}, {lit(today)}, "
        f"{n_rows}, {cnt['registered']}, {cnt['cancelled']}, {cnt['disappeared']}, {lit(bootstrap)}) "
        "ON CONFLICT (kind, region_code, contract_month, run_date) DO UPDATE SET n_deals = EXCLUDED.n_deals, "
        "n_registered = snapshot_runs.n_registered + EXCLUDED.n_registered, "
        "n_cancelled = snapshot_runs.n_cancelled + EXCLUDED.n_cancelled, "
        "n_disappeared = snapshot_runs.n_disappeared + EXCLUDED.n_disappeared;"
    )
    if extra:
        stmts.append(extra)   # 단지 속성 upsert 등을 같은 왕복·트랜잭션에(2026-12-06)
    stmts.append("COMMIT;")
    return "\n".join(stmts)


def apply_snapshot_pg(
    db: Db, region_code: str, contract_month: str, rows: list[Deal] | list[Rent], today: date, bootstrap: bool,
    kind: Kind = TRADE, extra_sql: str = "",
) -> list[Event]:
    known, rgst, dong = _load_known_rgst(db, kind, region_code, contract_month)
    foreign = load_foreign(db, kind, region_code, contract_month, [k for k in keyed(rows) if k not in known])
    d = diff_snapshot(known, rows, today, bootstrap, foreign)
    # 2026-12-06: 다시 보인 행 중 바뀐 것(사라졌다 돌아옴·등기일)만 SQL 에 싣는다. 전에는 매일 칸의 모든 키(하루 약 8만)를
    # 서울 DB 로 보내 DB 쪽에서 걸렀다(러너는 미국). 거르는 조건은 build_sql 의 WHERE 와 같고, 그 WHERE 도 그대로 둔다.
    for key in [k for k, x in d.seen_again.items()
                if not (known[k][1] or (kind.has_cancel and (_iso(getattr(x, "rgst_date", None)) != rgst.get(k)
                                                             or (getattr(x, "apt_dong", "") or None) != dong.get(k))))]:
        del d.seen_again[key]
    db.query(build_sql(kind, region_code, contract_month, len(rows) - len(foreign), d, today, bootstrap, extra_sql))
    return d.events


def _iso(v) -> str | None:
    return v.isoformat() if v else None


def _load_known_rgst(db: Db, k: Kind, region_code: str, contract_month: str) -> tuple[dict[str, tuple[bool, bool]], dict[str, str | None], dict[str, str | None]]:
    """load_known 과 같고, 매매는 등기일(문자열)·동도 함께 읽는다."""
    cancel = "is_cancelled" if k.has_cancel else "FALSE AS is_cancelled"
    rg = "rgst_date::text AS rgst, apt_dong AS dong" if k.has_cancel else "NULL AS rgst, NULL AS dong"
    rows = select(
        db,
        f"SELECT {k.key} AS key, {cancel}, disappeared, {rg} FROM {k.table} "
        f"WHERE region_code = {lit(region_code)} AND contract_month = {lit(contract_month)}",
    )
    return ({r["key"]: (bool(r["is_cancelled"]), bool(r["disappeared"])) for r in rows},
            {r["key"]: r["rgst"] for r in rows}, {r["key"]: r["dong"] for r in rows})


def load_foreign(db: Db, k: Kind, region_code: str, contract_month: str, keys: list[str]) -> frozenset[str]:
    """새로 넣으려는 키 중 다른 칸에 이미 있는 것 (경계 단지 중복)."""
    out: set[str] = set()
    for part in _chunks(keys, 1000):
        rows = select(
            db,
            f"SELECT {k.key} AS key FROM {k.table} WHERE {k.key} IN ({', '.join(lit(x) for x in part)}) "
            f"AND NOT (region_code = {lit(region_code)} AND contract_month = {lit(contract_month)})",
        )
        out.update(r["key"] for r in rows)
    return frozenset(out)


def should_bootstrap(db: Db, region_code: str, contract_month: str, today: date, kind: Kind = TRADE) -> bool:
    """처음 받는 칸일 때만 bootstrap 후보다. 그중
    - 그 시군구를 최근 3일(오늘 제외) 안에 받은 적이 없으면 bootstrap (첫 수집, 오래 끊긴 뒤 재개)
    - 그 시군구에서 이미 받은 가장 최근 달 이하이면 bootstrap (수집이 실패해 빠졌던 지난 칸)
    - 그 밖(새 달이 시작돼 처음 받는 칸)은 정상: 오늘 보이는 거래를 신규 등록으로 기록한다."""
    k, rc = lit(kind.name), lit(region_code)
    r = select(
        db,
        "SELECT "
        f"EXISTS (SELECT 1 FROM snapshot_runs WHERE kind = {k} AND region_code = {rc} "
        f"AND contract_month = {lit(contract_month)}) AS cell_seen, "
        f"EXISTS (SELECT 1 FROM snapshot_runs WHERE kind = {k} AND region_code = {rc} "
        f"AND run_date BETWEEN {lit(today)} - 3 AND {lit(today)} - 1) AS recent, "
        f"(SELECT max(contract_month) FROM snapshot_runs WHERE kind = {k} AND region_code = {rc}) AS max_month",
    )[0]
    if r["cell_seen"]:
        return False
    return not r["recent"] or (r["max_month"] is not None and contract_month <= r["max_month"])


class BootState:
    """should_bootstrap 을 칸마다 묻지 않고 종류마다 한 번(3개 질문) 읽어 두고 판단한다(2026-12-06: 칸마다 왕복 1번 = 하루 약 400번).
    판단 규칙은 should_bootstrap 과 같다. 칸을 반영하면 mark() 로 '받은 칸'·'가장 최근 달'을 갱신한다(오늘 기록은 'recent' 에 안 들어감)."""

    def __init__(self, db: Db, kind: Kind, regions: list[str], months: list[str], today: date):
        k, rs = lit(kind.name), ", ".join(lit(r) for r in regions)
        self.seen = {(r["region_code"], r["contract_month"]) for r in select(
            db, f"SELECT DISTINCT region_code, contract_month FROM snapshot_runs WHERE kind = {k} AND region_code IN ({rs}) "
                f"AND contract_month IN ({', '.join(lit(m) for m in months)})")}
        self.recent = {r["region_code"] for r in select(
            db, f"SELECT DISTINCT region_code FROM snapshot_runs WHERE kind = {k} AND region_code IN ({rs}) "
                f"AND run_date BETWEEN {lit(today)} - 3 AND {lit(today)} - 1")}
        self.max_month = {r["region_code"]: r["m"] for r in select(
            db, f"SELECT region_code, max(contract_month) AS m FROM snapshot_runs WHERE kind = {k} AND region_code IN ({rs}) GROUP BY 1")}

    def __call__(self, region_code: str, contract_month: str) -> bool:
        if (region_code, contract_month) in self.seen:
            return False
        m = self.max_month.get(region_code)
        return region_code not in self.recent or (m is not None and contract_month <= m)

    def mark(self, region_code: str, contract_month: str) -> None:
        self.seen.add((region_code, contract_month))
        m = self.max_month.get(region_code)
        if m is None or contract_month > m:
            self.max_month[region_code] = contract_month


def done_cells(db: Db, kind: Kind, regions: list[str], months: list[str]) -> set[tuple[str, str]]:
    """이미 한 번이라도 받은 (시군구, 계약월). 과거 이력 적재를 이어서 할 때 건너뛴다."""
    rows = select(
        db,
        f"SELECT DISTINCT region_code, contract_month FROM snapshot_runs WHERE kind = {lit(kind.name)} "
        f"AND region_code IN ({', '.join(lit(r) for r in regions)}) "
        f"AND contract_month IN ({', '.join(lit(m) for m in months)})",
    )
    return {(r["region_code"], r["contract_month"]) for r in rows}


def _sgg(d: Deal) -> str:
    """단지의 시군구 = 법정동 코드 앞 5자리. 2026-12-26: 국토부가 다른 구 응답에 섞어 준 거래로 처음 들어온 단지 3곳이 틀린 구로 남아 있었다."""
    b = (d.bjd_code or "")[:5]
    return b if b in REGIONS else d.region_code


def complexes_sql(deals: list[Deal], today: date) -> str:
    """실거래 응답의 단지 속성을 complexes 에 upsert (K-apt 연결용, 0008). 연결 결과(kapt_code)는 건드리지 않는다."""
    latest: dict[str, Deal] = {}
    for d in deals:
        if d.apt_seq and (d.apt_seq not in latest or d.contract_date >= latest[d.apt_seq].contract_date):
            latest[d.apt_seq] = d
    if not latest:
        return ""
    vals = ", ".join(
        "(" + ", ".join(lit(v) for v in (d.apt_seq, d.apt_name, _sgg(d), d.bjd_code or None, d.umd_name or None,
                                         d.jibun or None, d.road_addr or None, d.build_year, today)) + ")"
        for d in latest.values()
    )
    return (
        "INSERT INTO complexes (apt_seq, apt_name, region_code, bjd_code, umd_name, jibun, road_addr, build_year, updated_at) "
        f"VALUES {vals} ON CONFLICT (apt_seq) DO UPDATE SET apt_name = EXCLUDED.apt_name, region_code = EXCLUDED.region_code, "
        "bjd_code = COALESCE(EXCLUDED.bjd_code, complexes.bjd_code), umd_name = COALESCE(EXCLUDED.umd_name, complexes.umd_name), "
        "jibun = COALESCE(EXCLUDED.jibun, complexes.jibun), road_addr = COALESCE(EXCLUDED.road_addr, complexes.road_addr), "
        "build_year = COALESCE(EXCLUDED.build_year, complexes.build_year), updated_at = EXCLUDED.updated_at "
        # 2026-12-06: 값이 같으면 다시 쓰지 않는다(매일 단지 수천 행을 updated_at 만 바꿔 쓰던 것). updated_at 은 읽는 곳 없음
        "WHERE (complexes.apt_name, complexes.region_code, complexes.bjd_code, complexes.umd_name, complexes.jibun, complexes.road_addr, complexes.build_year) "
        "IS DISTINCT FROM (EXCLUDED.apt_name, EXCLUDED.region_code, COALESCE(EXCLUDED.bjd_code, complexes.bjd_code), COALESCE(EXCLUDED.umd_name, complexes.umd_name), "
        "COALESCE(EXCLUDED.jibun, complexes.jibun), COALESCE(EXCLUDED.road_addr, complexes.road_addr), COALESCE(EXCLUDED.build_year, complexes.build_year));"
    )
