"""배포 전 자료 자동 점검 (2026-12-26 사용자 '자동 점검 만들기'). site.yml 이 화면을 만든 뒤, 배포 전에 부른다.

    python -m jobs.data_check --dir house-check            # 점검 → 이상하면 텔레그램, 크게 틀렸으면 1 로 끝나 배포 안 함(어제 화면 그대로)
    python -m jobs.data_check --dir house-check --accept   # 일부러 줄인 것: 막지 않고 지금 값을 새 기준으로
    python -m jobs.data_check --dir house-check --dry      # 보내지도 저장하지도 않고 출력(Actions 에서는 쓰지 않음)

판정·기준은 collector/datacheck.py. 지난번 값은 user_state 'data_seen'(웹에서는 못 읽음).
로그에는 문제 이름표와 개수만(고른 지역 이름은 비공개). 점검 스스로 실패하면 알리고 배포는 막지 않는다.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

from collector import datacheck as C
from collector import telegram as T
from collector.db import Db, DbError, connect, lit, select
from collector.presale import sgg_of
from collector.regions import REGIONS
from collector.volume import not_bulk

SEEN = "data_seen"   # user_state: {at, rows, keys, ppm, zones, picked, open}
TEMPLATE = Path(__file__).resolve().parents[1] / "tools" / "prototype" / "template_v2.html"

DIST = ("6371000 * 2 * asin(least(1, sqrt(power(sin(radians(({a}.lat - {b}.lat)::float8 / 2)), 2) + cos(radians({a}.lat::float8)) * cos(radians({b}.lat::float8))"
        " * power(sin(radians(({a}.lng - {b}.lng)::float8 / 2)), 2))))")


def _center(by: str) -> str:
    return (f"SELECT {by}, count(*) c, percentile_cont(0.5) WITHIN GROUP (ORDER BY lat) lat, percentile_cont(0.5) WITHIN GROUP (ORDER BY lng) lng "
            f"FROM complexes WHERE lat IS NOT NULL AND lifezone_id IS NOT NULL GROUP BY {by}")


def _far(k: str, name: str, table: str, label: str, by: str, on: str, m: int, extra: str = "") -> str:
    """중심(단지 좌표의 중앙)에서 m 미터 넘게 떨어진 줄. 🔧 m = 2026-12-26 실제 최댓값보다 넉넉하게."""
    return (f"SELECT {lit(k)} k, {lit(name)} AS name, count(*) total, count(*) FILTER (WHERE d > {m}) bad, (array_agg(nm) FILTER (WHERE d > {m}))[1] ex "
            f"FROM (SELECT a.{label} nm, {DIST.format(a='a', b='b')} d FROM {table} a JOIN ({_center(by)}) b ON {on} WHERE a.lat IS NOT NULL{extra}) x")


PLACES = " UNION ALL ".join([
    # 실제 최댓값: 공고 4.7km, 단지↔생활권 6.1km, 단지↔동 5.4km(5곳 이상인 동만), 단지↔시군구 30km(섬), 구역↔시군구 12.1km
    _far("presale_zone", "분양 공고의 생활권:", "presale", "name", "lifezone_id", "b.lifezone_id = a.lifezone_id", 8000),
    _far("complex_zone", "아파트 단지의 생활권:", "complexes", "apt_name", "lifezone_id", "b.lifezone_id = a.lifezone_id", 9000),
    _far("complex_dong", "아파트 단지의 좌표:", "complexes", "apt_name", "region_code, umd_name", "b.region_code = a.region_code AND b.umd_name = a.umd_name", 8000, " AND b.c >= 5"),
    _far("complex_sgg", "아파트 단지의 시군구:", "complexes", "apt_name", "region_code", "b.region_code = a.region_code", 40000),
    _far("redev_sgg", "재건축·재개발 구역의 시군구:", "redev_zone", "zone_nm", "region_code", "b.region_code = a.region_code", 18000),
    "SELECT 'complex_code', '아파트 단지의 시군구 코드:', count(*), count(*) FILTER (WHERE region_code <> left(bjd_code, 5)), "
    "(array_agg(apt_name) FILTER (WHERE region_code <> left(bjd_code, 5)))[1] FROM complexes WHERE bjd_code IS NOT NULL",
    # 입주 예정은 좌표가 없다 → 붙은 생활권의 중심이 그 시군구 단지들이 있는 네모(5km쯤 넓힘 🔧) 밖이면 틀린 것(12-05 오류가 이 모양).
    # 생활권에 그 시군구 단지가 있는지로 보면 과천주암(서초)·성남금토(판교)처럼 맞닿은 곳이 걸린다
    "SELECT 'ipju_zone', '입주 예정 단지의 생활권:', count(*), count(*) FILTER (WHERE NOT ok), (array_agg(name) FILTER (WHERE NOT ok))[1] "
    "FROM (SELECT i.name, z.lat BETWEEN g.a - 0.05 AND g.b + 0.05 AND z.lng BETWEEN g.c - 0.06 AND g.d + 0.06 ok FROM ipju_plan i "
    f"JOIN ({_center('lifezone_id')}) z ON z.lifezone_id = i.lifezone_id "
    "JOIN (SELECT region_code, min(lat) a, max(lat) b, min(lng) c, max(lng) d FROM complexes WHERE lat IS NOT NULL GROUP BY 1) g ON g.region_code = i.region_code) x",
    *(f"SELECT 'orphan_{t}', '{n}의 생활권 번호:', count(*), count(*) FILTER (WHERE lifezone_id NOT IN (SELECT zone_id FROM lifezone)), NULL FROM {t} WHERE lifezone_id IS NOT NULL"
      for t, n in (("complexes", "아파트 단지"), ("presale", "분양 공고"), ("ipju_plan", "입주 예정 단지"), ("presale_react", "과거 입주 반응"))),
])

# 2027-01-01: 전월세 원본은 달이 바뀌면 지난달 것만 남기고 파일로 옮겨서, 매달 1일에 DB 줄 수가 반 토막 난 것처럼 보여 배포가 막혔다.
# → 옮기지 않는 월별 요약의 지난 4개월로 센다. 원본이 통째로 비면 아래 FRESH('전월세')가 알린다. 기준값 이름이 바뀌어 첫날은 비교 없이 저장만
RENTM = "rent_monthly WHERE contract_month >= to_char(current_date - interval '4 months', 'YYYYMM') AND contract_month < to_char(current_date, 'YYYYMM')"

ROWS = " UNION ALL ".join(f"SELECT '{k}' k, count(*) n FROM {q}" for k, q in {
    "complexes": "complexes", "ref": "complex_metrics WHERE ref_10k IS NOT NULL", "geo": "complexes WHERE lat IS NOT NULL", "zoned": "complexes WHERE lifezone_id IS NOT NULL",
    "lifezone": "lifezone", "deals": "deals WHERE contract_date > current_date - 90", "rentm": RENTM, "presale": "presale",
    "ipju": "ipju_plan", "redev": "redev_zone", "kapt": "kapt_complexes", "rone": "rone_weekly", "kb": "kb_weekly", "region_monthly": "region_monthly",
    "macro": "macro_monthly", "right": "right_deals", "drive": "complex_drive", "gongsi": "complex_gongsi"}.items())

# 2026-12-30: 새로 지은 임대용 단지를 업체가 통째로 산 거래(하루에 한 단지 309건)로 한 구가 +27% 튄 것처럼 알림 → 화면 계산처럼 일괄 매매를 뺀다.
# 기준값 이름을 price → ppm 으로 바꿔, 옛 방식으로 잰 값과 비교해 또 튄 것처럼 보이지 않게 한다(첫날은 비교 없이 새 기준만 저장)
PRICE = (f"SELECT region_code r, percentile_cont(0.5) WITHIN GROUP (ORDER BY price_10k / area_m2) p FROM deals "
         f"WHERE contract_date > current_date - 180 AND NOT is_cancelled AND {not_bulk()} GROUP BY 1 HAVING count(*) >= 100")

# 최근 주가 한도보다 크게 움직인 지역. 🔧 역대 최대: 매매 2.95%, 전세 3.05%, 수급 26.6%
JUMPS = ("WITH w AS (SELECT stat, cls_id, week_date, value, lag(value) OVER (PARTITION BY stat, cls_id ORDER BY week_date) p FROM rone_weekly WHERE week_date > current_date - 60), "
         "x AS (SELECT stat, abs(value / nullif(p, 0) - 1) * 100 c FROM w WHERE week_date = (SELECT max(week_date) FROM rone_weekly)) "
         "SELECT stat k, stat AS name, '%' unit, count(*) FILTER (WHERE c > CASE WHEN stat LIKE '%supply' THEN 35 ELSE 3.5 END) n, max(c) mx FROM x GROUP BY 1")
STAT = {"sale": "부동산원 매매 지수", "jeonse": "부동산원 전세 지수", "sale_supply": "매매 수급 지수", "jeonse_supply": "전세 수급 지수"}


def _month(col: str, table: str, where: str = "") -> str:
    """'202610'·'2026-10' → 그 달 마지막 날."""
    return f"(SELECT (to_date(max(replace({col}, '-', '')), 'YYYYMM') + interval '1 month - 1 day')::date::text FROM {table}{where})"


# (이름표, 사용자에게 보이는 이름, 마지막 날 SQL, 며칠 지나면 오래됨 🔧). 주간 지수는 명절에 한 주 쉬어 17일까지 정상, 월간은 다음 달 말 발표라 65일까지 정상
FRESH = [
    ("deals", "실거래", "(SELECT max(first_seen_date)::text FROM deals)", 4),
    ("rents", "전월세", "(SELECT max(first_seen_date)::text FROM rents)", 4),
    ("right", "분양권·입주권", "(SELECT max(first_seen_date)::text FROM right_deals)", 7),
    ("metrics", "단지 기준 시세", "(SELECT max(asof)::text FROM complex_metrics)", 3),
    ("rone", "부동산원 주간 지수", "(SELECT max(week_date)::text FROM rone_weekly WHERE stat = 'sale')", 19),
    ("kb", "KB 매수심리", "(SELECT max(week_date)::text FROM kb_weekly)", 19),
    ("presale", "청약 공고", "(SELECT max(updated)::text FROM presale)", 9),
    ("ipju", "입주 예정", "(SELECT max(loaded)::text FROM ipju_plan)", 10),
    ("ipju_file", "입주 예정 원본 파일(반년마다 나옴)", "(SELECT to_date(max(substring(file_name from '[0-9]{8}$')), 'YYYYMMDD')::text FROM ipju_plan)", 270),
    ("redev", "서울 재건축·재개발 단계", "(SELECT max(fetched_at)::text FROM redev_zone WHERE src = 'seoul')", 16),
    ("base_rate", "기준금리", _month("period", "macro_monthly", " WHERE series = 'base_rate'"), 45),
    ("mortgage", "주담대 금리", _month("period", "macro_monthly", " WHERE series = 'mortgage_rate'"), 75),
    ("unsold", "미분양", _month("period", "unsold_sgg"), 75),
    ("buyer", "매입자 거주지", _month("period", "buyer_residence"), 75),
    ("sentiment", "소비심리", _month("period", "region_monthly", " WHERE series = 'sentiment'"), 75),
    ("jeonse_ratio", "지역 전세가율", _month("period", "region_monthly", " WHERE series = 'jeonse_ratio'"), 75),
    ("auction", "경매 낙찰가율", _month("period_month", "auction_stats"), 75),
]


def _get(db: Db, k: str):
    got = select(db, f"SELECT v FROM user_state WHERE k = {lit(k)}")
    v = got[0]["v"] if got else None
    return json.loads(v) if isinstance(v, str) and v[:1] in "[{" else v


def by_address(db: Db) -> list[dict]:
    """주소에 적힌 시군구와 저장한 시군구 코드가 다른 줄(공고·입주 예정)."""
    out = []
    for t, name in (("presale", "분양 공고의 시군구:"), ("ipju_plan", "입주 예정 단지의 시군구:")):
        rows = [r for r in select(db, f"SELECT name, address, region_code FROM {t} WHERE region_code IS NOT NULL")]
        bad = [r for r in rows if (g := sgg_of(r["address"], REGIONS)) and g != r["region_code"]]
        out.append({"k": f"addr_{t}", "name": name, "total": len(rows), "bad": len(bad), "ex": bad[0]["name"] if bad else None})
    return out


def screen_keys(folder: str) -> dict[str, int]:
    """완성된 화면 자료의 칸마다 개수(목록·사전만)."""
    out: dict[str, int] = {}
    for f in ("data.json", "data2.json", "jq.json"):
        d = json.loads((Path(folder) / f).read_text(encoding="utf-8"))
        if f == "jq.json":
            d = {"v2_jq": d}
        out |= {k: len(v) for k, v in d.items() if isinstance(v, (list, dict))}
    return out


def check(db: Db, folder: str, old: dict, today: date) -> tuple[list[C.Problem], dict]:
    rows = {r["k"]: int(r["n"]) for r in select(db, ROWS)}
    price = {r["r"]: round(float(r["p"]), 1) for r in select(db, PRICE)}
    zone = {r["zone_id"]: r["name"] for r in select(db, "SELECT zone_id, name FROM lifezone")}
    picked = [z for z in (_get(db, "v2-mkregs") or []) if isinstance(z, str) and z.startswith("Z")]
    keys = screen_keys(folder)
    fr = select(db, " UNION ALL ".join(f"SELECT {lit(k)} k, {lit(n)} AS name, {q} last, {d} days" for k, n, q, d in FRESH))
    found = (C.places(select(db, PLACES) + by_address(db)) + C.zones(old.get("zones") or {}, zone, picked, old.get("picked") or {})
             + C.screen(old.get("keys") or {}, keys, TEMPLATE.read_text(encoding="utf-8")) + C.counts({k: v for k, v in (old.get("rows") or {}).items() if k in rows}, rows)
             + C.prices(old.get("ppm") or {}, price, REGIONS) + C.index_jumps([{**r, "name": STAT.get(r["k"], r["k"])} for r in select(db, JUMPS)])
             + C.fresh(fr, today))
    new = {"at": today.isoformat(), "rows": rows, "keys": keys, "ppm": price, "zones": {k: v[:6] for k, v in zone.items()},
           "picked": {z: zone[z] for z in picked if z in zone}}
    return found, new


def message(tell: list[C.Problem], fixed: list[str], blocked: bool) -> str | None:
    if not tell and not fixed:
        return None
    out = []
    if tell:
        out = [f"🩺 <b>자료 점검</b> · 이상 {len(tell)}건", ""]
        out += [f"{'🔴' if p.block else '🟡'} {html.escape(p.text, quote=False)}" for p in tell[:12]] + ([f"… 외 {len(tell) - 12}건"] if len(tell) > 12 else [])
        out += ["", "사이트는 틀린 숫자가 안 나오게 <b>지난 화면 그대로</b> 두었어요." if blocked else "사이트는 평소처럼 갱신했어요.",
                "클로드에게 '자료 점검 고쳐줘'라고 하세요."]
    if fixed:
        out += ([""] if out else ["🩺 <b>자료 점검</b>", ""]) + ["✅ 해결됨: " + html.escape(t, quote=False) for t in fixed[:6]]
    return "\n".join(out)


def save(db: Db, v: dict) -> None:
    db.query(f"INSERT INTO user_state (k, v) VALUES ({lit(SEEN)}, {lit(json.dumps(v, ensure_ascii=False))}::jsonb) "
             "ON CONFLICT (k) DO UPDATE SET v = EXCLUDED.v, updated_at = now();")


def run(db: Db, folder: str, accept: bool = False, dry: bool = False, today: date | None = None) -> int:
    today = today or datetime.now(T.KST).date()
    old = _get(db, SEEN) or {}
    found, new = check(db, folder, old, today)
    blocked = any(p.block for p in found) and not accept
    tell, fixed, opened = C.plan(found, old.get("open") or {}, today)
    text = message(tell, fixed, blocked)
    if dry:
        print(text or "이상 없음")
        return int(blocked)
    # 막은 날은 비교 기준을 바꾸지 않는다(내일도 옛 값과 비교). 같은 날 여러 번 배포해도 막힌 글은 하루 한 번
    keep = {**old, "at": today.isoformat(), "open": opened} if blocked else {**new, "open": opened}
    if blocked:
        keep["blocked"] = today.isoformat()
    again = blocked and old.get("blocked") == today.isoformat()
    got = T.send_or_keep(db, text) if text and not again else "none"
    save(db, keep)
    print(f"  자료 점검: 이상 {len(found)}건(막음 {sum(p.block for p in found)}) · 알림 {len(tell)}건 · {got}" + (" · 받아들임" if accept else ""))
    for p in found:
        print(f"    {'막음' if p.block else '알림'} {p.key}")
    if blocked:
        print("자료가 크게 틀려 배포하지 않음. 일부러 바꾼 것이면 site 를 accept 로 다시 실행", file=sys.stderr)
    return int(blocked)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="build_v2 --web 결과 폴더")
    ap.add_argument("--db", choices=["api", "psql"])
    ap.add_argument("--accept", action="store_true", help="막지 않고 지금 값을 새 기준으로")
    ap.add_argument("--dry", action="store_true", help="보내지도 저장하지도 않고 출력")
    a = ap.parse_args(argv)
    if a.dry and os.environ.get("GITHUB_ACTIONS"):
        print("[data_check] Actions 에서는 --dry 를 쓰지 않음(고른 지역 이름이 로그에 남음)", file=sys.stderr)
        return 2
    db = None
    try:
        db = connect(a.db)
        return run(db, a.dir, a.accept, a.dry)
    except (DbError, T.TelegramError, OSError, ValueError, KeyError, TypeError) as e:
        # 점검이 고장 나도 화면 갱신은 막지 않는다. 대신 조용히 넘어가지 않게 알린다
        print(f"[data_check] 점검을 못 함: {type(e).__name__}", file=sys.stderr)
        if db is not None and not a.dry:
            try:
                T.send_or_keep(db, "🩺 <b>자료 점검</b>을 오늘 못 했어요(사이트는 갱신). 클로드에게 '자료 점검 고쳐줘'라고 하세요.")
            except (DbError, T.TelegramError, OSError):
                pass
        return 0


if __name__ == "__main__":
    sys.exit(main())
