"""볼 값 알림 (2026-12-30 사용자 '볼 값 알림 켜기'): 단지마다 '이 값이면 볼 만하다'를 정해 두고, 거래·호가가 그 값에 닿으면 텔레그램으로.

- 볼 값은 비공개: user_state 'buy_vals' = {"at": 정한 날, "l": [[단지번호, 평형, 볼 값(만), …], …]} 에만 둔다. 코드·커밋·로그에 단지나 값을 적지 않는다
  (SQL 에도 값을 넣지 않고 DB 안에서 합친다. 오류 글에도 내용을 싣지 않는다)
- 거래: 새로 신고된 매매가 볼 값 이하면 🎯, 볼 값 + 5% 🔧 안이면 👀. 1층·직거래·취소, 앞 1년 가운데 값의 65% 미만(race.ODD_RATIO)은 뺌
- 호가: 저장한 최저 호가가 볼 값 위 → 아래로 새로 내려왔을 때만. 마지막으로 본 최저 호가를 'buy_seen' 에 기억(보낸 뒤에만 고침)
- 금요일 요약: 최저 호가가 볼 값에 가까운 5곳(저장한 지 30일 🔧 안)
"""

from __future__ import annotations

import html
import json
import sys

from collector.db import Db, DbError, lit, select
from collector.race import ODD_RATIO

VALS, SEEN = "buy_vals", "buy_seen"
NEAR = 0.05       # 🔧 볼 값보다 이만큼 안이면 '가까워요'
AREA = 3.5        # 전용 ㎡ 차이 허용
FRESH_DAYS = 30   # 🔧 금요일 요약에 쓰는 호가의 나이
MAX_LINES = 5     # 한 번에 자세히 보여 주는 거래 수
TODAY = "(now() AT TIME ZONE 'Asia/Seoul')::date"

_B = f"""b AS (SELECT x ->> 0 s, (x ->> 1)::int ag, (x ->> 2)::int val FROM user_state u, jsonb_array_elements(u.v -> 'l') x WHERE u.k = '{VALS}'),
nm AS (SELECT c.apt_seq s, coalesce(CASE WHEN extract(year FROM k.use_date) > c.build_year + 10 THEN k.kapt_name END, c.apt_name) n
  FROM complexes c LEFT JOIN kapt_complexes k USING (kapt_code) WHERE c.apt_seq IN (SELECT s FROM b)
  UNION ALL SELECT pc_seq, apt_name FROM presale_complexes WHERE pc_seq IN (SELECT s FROM b))"""

_J = f"""{_B},
d AS (SELECT deal_key k, apt_seq s, NULL::text s2, area_m2::float m2, floor, price_10k p, contract_date cd, first_seen_date fs, NULL::text kind, deal_type
  FROM deals WHERE NOT is_cancelled AND apt_seq IN (SELECT s FROM b) AND contract_date > {TODAY} - 460
  UNION ALL SELECT deal_key, apt_seq, pc_seq, area_m2::float, floor, price_10k, contract_date, first_seen_date, kind, deal_type
  FROM right_deals WHERE NOT is_cancelled AND (apt_seq IN (SELECT s FROM b) OR pc_seq IN (SELECT s FROM b)) AND contract_date > {TODAY} - 460),
j AS (SELECT b.s, b.ag, b.val, d.k, d.floor, d.p, d.cd, d.fs, d.kind FROM b JOIN d ON b.s IN (d.s, d.s2) AND abs(d.m2 - b.ag) <= {AREA}
  WHERE coalesce(d.floor, 2) > 1 AND d.deal_type IS DISTINCT FROM '직거래')"""


def _safe(what: str, f, empty):
    """볼 값 때문에 원래 알림이 막히지 않게. 오류 글(SQL 조각이 섞일 수 있음)은 싣지 않는다."""
    try:
        return f()
    except (DbError, KeyError, TypeError, ValueError) as e:
        print(f"  볼 값 {what} 확인 실패({type(e).__name__})", file=sys.stderr)
        return empty


def new_deals(db: Db, days: int) -> list[dict]:
    """days 일 안에 처음 본 거래 중 볼 값 +5% 이하. 볼 값에 많이 내려온 순."""
    return select(db, f"""WITH {_J}
SELECT n.s, n.ag, n.val, n.floor, n.p, n.cd::text cd, n.kind, nm.n AS name,
  (SELECT q.p FROM j q WHERE q.s = n.s AND q.ag = n.ag AND q.k <> n.k AND q.cd < n.cd ORDER BY q.cd DESC, q.k LIMIT 1) prev
FROM j n LEFT JOIN nm ON nm.s = n.s
WHERE n.fs > {TODAY} - {int(days)} AND n.p <= n.val * {1 + NEAR}
  AND n.p >= coalesce((SELECT {ODD_RATIO} * percentile_cont(0.5) WITHIN GROUP (ORDER BY q.p) FROM j q
    WHERE q.s = n.s AND q.ag = n.ag AND q.k <> n.k AND q.cd BETWEEN n.cd - 365 AND n.cd), 0)
ORDER BY n.p::float / n.val, n.cd""")


def asks(db: Db) -> list[dict]:
    """단지·평형마다 마지막으로 저장한 호가의 가장 싼 두 집(같은 집 중복은 하나로, notify.ask_one 과 같은 기준)."""
    return select(db, f"""WITH {_B},
nv AS MATERIALIZED (SELECT e.key s, e.value v FROM user_state u, jsonb_each(u.v) e WHERE u.k = 'v2-naver' AND e.key IN (SELECT s FROM b)),
ld AS (SELECT nv.s, max(k) d FROM nv, jsonb_object_keys(nv.v) k GROUP BY 1),
a AS (SELECT DISTINCT b.s, b.ag, b.val, ld.d, (x ->> 'p')::int p, coalesce(x ->> 'fl', '') fl, coalesce(x ->> 'dong', '') dong, x ->> 'ex' ex
  FROM b JOIN ld USING (s) JOIN nv USING (s), jsonb_array_elements(nv.v -> ld.d) x
  WHERE x ->> 't' = '매매' AND abs((x ->> 'ex')::float - b.ag) <= {AREA}),
r AS (SELECT *, row_number() OVER (PARTITION BY s, ag ORDER BY p, fl, dong, ex) i FROM a)
SELECT r.s, r.ag, r.val, r.d, r.p, r.fl, nm.n AS name, (SELECT q.p FROM r q WHERE q.s = r.s AND q.ag = r.ag AND q.i = 2) p2,
  ({TODAY} - r.d::date) age FROM r LEFT JOIN nm ON nm.s = r.s WHERE r.i = 1 ORDER BY r.p::float / r.val""")


def _key(r: dict) -> str:
    return f"{r['s']}|{r['ag']}"


def seen(db: Db) -> dict:
    got = select(db, f"SELECT v FROM user_state WHERE k = '{SEEN}'")
    v = got[0]["v"] if got else {}
    return (json.loads(v) if isinstance(v, str) else v) or {}


def pct(p, val) -> str:
    return f"{(float(p) / float(val) - 1) * 100:+.1f}%".replace("-", "−")


def _name(r: dict) -> str:
    fl = str(r.get("floor") if r.get("floor") is not None else r.get("fl") or "")
    return f"{html.escape(r['name'] or '이름 없는 단지')} {r['ag']}㎡" + (f" {fl}층" if fl else "")


def deal_text(rows: list[dict], eok) -> list[str]:
    out = []
    for r in rows[:MAX_LINES]:
        hit = r["p"] <= r["val"]
        m, d = r["cd"][5:].split("-")
        sub = f"{int(m)}.{d} 계약" + (f" · {r['kind']}" if r.get("kind") else "")
        if r.get("prev") and r["prev"] != r["p"]:
            sub += f" · 앞 거래보다 {eok(abs(r['p'] - r['prev']))} {'낮음' if r['p'] < r['prev'] else '높음'}"
        out.append(f"{'🎯 <b>볼 값에 닿았어요</b>' if hit else '👀 <b>볼 값에 가까워요</b>'}\n{_name(r)}\n<b>{eok(r['p'])}</b> 거래 · 볼 값 {eok(r['val'])}"
                   + ("" if r["p"] == r["val"] else f" ({pct(r['p'], r['val'])})") + f"\n{sub}\n")
    if len(rows) > MAX_LINES:
        out.append(f"… 외 {len(rows) - MAX_LINES}건\n")
    return out


def ask_text(rows: list[dict], old: dict, eok) -> list[str]:
    """지난번 본 최저 호가가 볼 값 위였는데 이번에 볼 값 이하인 곳만. 처음 보는 단지는 기억만 한다."""
    out = []
    for r in rows:
        was = old.get(_key(r))
        if was is None or not r["p"] <= r["val"] < was:
            continue
        out.append(f"🎯 <b>호가가 볼 값 아래예요</b>\n{_name(r)}\n<b>{eok(r['p'])}</b> · 볼 값 {eok(r['val'])}" + ("" if r["p"] == r["val"] else f" ({pct(r['p'], r['val'])})")
                   + f"\n지난 저장 {eok(was)}에서 {eok(was - r['p'])} 내림" + (f"\n그다음 싼 매물은 {eok(r['p2'])}" if r.get("p2") else "") + "\n")
    return out


def daily(db: Db, days: int, eok, keep: list | None = None) -> list[str]:
    """매일 알림 맨 위에 넣을 줄. keep 에는 보낸 뒤 기억할 최저 호가(mark 에 넘김)."""
    out = _safe("거래", lambda: deal_text(new_deals(db, days), eok), [])

    def f():
        rows, old = asks(db), seen(db)
        if keep is not None:
            keep.append({**old, **{_key(r): r["p"] for r in rows}})
        return ask_text(rows, old, eok)
    return out + _safe("호가", f, [])


def mark(db: Db, keep: list) -> None:
    if keep and keep[0]:
        _safe("기억", lambda: db.query(f"INSERT INTO user_state (k, v) VALUES ('{SEEN}', {lit(json.dumps(keep[0]))}::jsonb) "
                                     "ON CONFLICT (k) DO UPDATE SET v = EXCLUDED.v, updated_at = now();"), None)


def weekly(db: Db, eok, n: int = 5) -> list[str]:
    def f():
        rows = [r for r in asks(db) if r["age"] <= FRESH_DAYS][:n]
        if not rows:
            return []
        h = select(db, f"WITH {_J} SELECT count(*) n FROM j WHERE cd > {TODAY} - 90 AND p <= val")[0]["n"]
        return ["\n🎯 <b>볼 값에 가까운 곳</b> (최저 호가)"] + [
            f"{'🟢' if r['p'] <= r['val'] else '⚪'} {_name({**r, 'fl': ''})} <b>{eok(r['p'])}</b> ({pct(r['p'], r['val'])})" for r in rows] + [
            f"90일 안 볼 값 이하 거래: {f'{h}건' if h else '없음'}"]
    return _safe("요약", f, [])
