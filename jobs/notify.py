"""텔레그램 알림 (collector/telegram.py). notify.yml 이 부른다.

    python -m jobs.notify daily     # 매일 수집(daily-snapshot) 끝난 뒤: 관심 단지 새 실거래(급매·신고가 표시). 없으면 안 보냄
    python -m jobs.notify weekly    # 금요일 19시: 서울·경기·수도권 주간 매매 변동, 관심 단지 이번 주 거래, 정책 후보
    python -m jobs.notify test      # 연결 확인 한 줄
    python -m jobs.notify apt       # 아직 안 알린 청약 공고만(손으로 한 번)
    (daily 에는 새 청약 공고도: jobs/presale.py --recent 가 05:23 에 받은 공고 중 처음 보는 것, 2026-12-11 사용자)
    python -m jobs.notify flowask   # 토요일 오전: 흐름 칸 대장 단지 호가 저장할 때(마지막 저장 12일+ 곳이 있을 때만) — ask_remind.yml

시장 탭 핵심 신호가 바뀐 알림은 여기가 아니라 jobs/signal_alert.py (site.yml 이 화면 배포 뒤에).

관심 단지 = 웹 화면에서 ♡ 한 단지(user_state 'v2-watch2'). 급매 = 그 단지·평형 기준 시세보다 5% 이상 싸게(1층·직거래 제외),
신고가 = 신고 당시 그 평형 최고가(prev_high_10k)보다 비싸게. 기준은 화면과 같다.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from collector import buyval
from collector import telegram as T
from collector.db import Db, DbError, connect, lit, select
from collector.promises import PROMISES, overdue as promise_overdue
from collector.newtowns import NEWTOWNS, mismatches, presale_rows, presale_sql
from collector.policy import UPCOMING, upcoming
from collector.projects import PROJECTS
from collector.provenance import STALE_DAYS, grade, stale
from collector.regions import REGIONS

KST = ZoneInfo("Asia/Seoul")
SITE = os.environ.get("HC_SITE_URL", "")   # 없으면 site.yml 이 배포 때 저장한 user_state 'site_url'


def eok(v) -> str:
    v = float(v)
    return f"{v / 10000:.2f}".rstrip("0").rstrip(".") + "억" if v >= 10000 else f"{v:,.0f}만"


def watch(db: Db) -> list[str]:
    got = select(db, "SELECT v FROM user_state WHERE k = 'v2-watch2'")
    if not got:
        return []
    v = got[0]["v"]
    v = json.loads(v) if isinstance(v, str) else v
    seqs = [str(s) for s in v if s]
    # 단지 번호가 바뀐 곳(재건축 새 단지 0072, 분양 단지가 실제 단지로 0070)은 새 번호로. 화면을 열면 서버 기록도 같은 규칙으로 바뀐다
    mp = {r["o"]: r["n"] for r in select(db, "SELECT old_seq o, new_seq n FROM complex_successor UNION ALL SELECT pc_seq, apt_seq FROM presale_complexes WHERE apt_seq IS NOT NULL")}
    return list(dict.fromkeys(mp.get(s, s) for s in seqs))


def tag(d: dict) -> str:
    p, ref, hi = float(d["price_10k"]), d.get("ref_10k"), d.get("prev_high_10k")
    out = []
    if hi and p > float(hi):
        out.append("🔺신고가")
    if ref and d["deal_type"] != "직거래" and str(d["floor"]) not in ("1", "-1") and p <= float(ref) * 0.95:
        out.append("🔻급매")
    gap = f" ({(p / float(ref) - 1) * 100:+.1f}%)" if ref else ""
    return gap + (" " + " ".join(out) if out else "")


def deals(db: Db, seqs: list[str], days: int) -> list[dict]:
    if not seqs:
        return []
    ins, since = ", ".join(lit(s) for s in seqs), f"(now() AT TIME ZONE 'Asia/Seoul')::date - {int(days)}"
    # 매매 + 분양권·입주권(0069, 신축·재건축은 등기 전까지 여기만). kind 가 있으면 권리 거래
    return select(db, f"""SELECT * FROM (
SELECT d.apt_seq, d.apt_name, d.area_m2, d.floor, d.price_10k, d.contract_date::text cd, d.deal_type, d.prev_high_10k, m.ref_10k, NULL::text kind
FROM deals d LEFT JOIN complex_metrics m ON m.apt_seq = d.apt_seq AND m.area_group = d.area_group
WHERE NOT d.is_cancelled AND d.apt_seq IN ({ins}) AND d.first_seen_date > {since}
UNION ALL
SELECT r.apt_seq, coalesce(k.kapt_name, r.apt_name), r.area_m2, r.floor, r.price_10k, r.contract_date::text, r.deal_type, NULL, NULL, r.kind
FROM right_deals r LEFT JOIN complexes c ON c.apt_seq = r.apt_seq LEFT JOIN kapt_complexes k ON k.kapt_code = c.kapt_code
WHERE NOT r.is_cancelled AND (r.apt_seq IN ({ins}) OR r.pc_seq IN ({ins})) AND r.first_seen_date > {since}) x
ORDER BY apt_name, cd""")


def deal_lines(rows: list[dict]) -> list[str]:
    return [f"🏠 {html.escape(r['apt_name'])} {float(r['area_m2']):.0f}㎡ {r['floor']}층 <b>{eok(r['price_10k'])}</b>{tag(r)} · {r['cd'][5:]} 계약"
            + (" · 직거래" if r["deal_type"] == "직거래" else "") + (f" · {r['kind']}" if r.get("kind") else "") for r in rows]


def site(db: Db) -> str:
    if SITE:
        return SITE
    got = select(db, "SELECT v FROM user_state WHERE k = 'site_url'")
    v = got[0]["v"] if got else ""
    return json.loads(v) if isinstance(v, str) and v.startswith('"') else (v or "")


DB_WARN_MB = 450   # Supabase 무료 한도 500MB. 넘으면 매일 알림에 경고(정리 방법은 HANDOFF 'DB 용량')


def db_mb(db: Db) -> int:
    return int(select(db, "SELECT pg_database_size(current_database()) / 1048576 AS mb")[0]["mb"])


REDEV_NEAR_M = 2000   # 상세 탭 지도와 같은 반경


def redev_changes(db: Db, seqs: list[str]) -> list[dict]:
    """알리지 않은 정비구역 단계 변화(0077) 중 관심 단지 2km 안. 바로 전 단계가 있는 것만(처음 생긴 구역은 변화가 아님)."""
    if not seqs:
        return []
    ins = ", ".join(lit(s) for s in seqs)
    return select(db, f"""SELECT h.code, z.zone_nm, z.biz_type, h.stage, h.stage_no, p.stage prev, p.stage_no prev_no, h.first_seen::text d,
       (SELECT c.apt_name FROM complexes c WHERE c.apt_seq IN ({ins}) AND c.lat IS NOT NULL
          ORDER BY (c.lat - z.lat) ^ 2 + ((c.lng - z.lng) * 0.79) ^ 2 LIMIT 1) near_name
FROM redev_stage_hist h JOIN redev_zone z ON z.code = h.code AND z.stage = h.stage
JOIN LATERAL (SELECT stage, stage_no FROM redev_stage_hist p WHERE p.code = h.code AND p.stage <> h.stage AND p.first_seen < h.first_seen
              ORDER BY p.first_seen DESC LIMIT 1) p ON true
WHERE NOT h.notified AND z.lat IS NOT NULL AND EXISTS (SELECT 1 FROM complexes c WHERE c.apt_seq IN ({ins}) AND c.lat IS NOT NULL
  AND 6371000 * 2 * asin(sqrt(sin(radians(z.lat - c.lat) / 2) ^ 2 + cos(radians(c.lat)) * cos(radians(z.lat)) * sin(radians(z.lng - c.lng) / 2) ^ 2)) <= {REDEV_NEAR_M})
ORDER BY h.first_seen, z.zone_nm""")


def mark_redev(db: Db) -> None:
    db.query("UPDATE redev_stage_hist SET notified = true WHERE NOT notified;")


# 새 청약 공고(2026-12-11 사용자). 사이트 계획 탭 '넣을 수 있는 청약'(tools/prototype/extract.py v2_apt)과 같은 조건: 임대 빼고 접수가 안 끝난 것
APT_LIVE = ("(rent_type IS NULL OR rent_type NOT LIKE '%임대%') "
            "AND coalesce(rcept_end, r1_end, sp_end, notice_date + 30) >= (now() AT TIME ZONE 'Asia/Seoul')::date")
APT_MAX = 8   # 한 번에 줄로 보이는 공고. 나머지는 '외 N건'


def apt_new(db: Db) -> tuple[list[dict], list[str]]:
    """알리지 않은 청약 공고(presale.tg_sent 0096). (알릴 공고, '알림 끝' 표시할 번호 전부 — 임대·접수 끝난 것은 알리지 않고 넘김).
    칸이 아직 없으면(마이그레이션 전) 빈 것 — 다른 알림은 그대로 간다."""
    try:
        rows = select(db, f"""SELECT house_no h, name nm, address ad, dtl_type ty, sp_start::text ss, sp_end::text se,
       coalesce(r1_start, rcept_start)::text rs, coalesce(r1_end, rcept_end)::text re, win_date::text w, url u,
       price59_10k p59, price84_10k p84, lfe_first lf, rcept_start::text cs, rcept_end::text ce, ({APT_LIVE}) ok
FROM presale WHERE tg_sent IS NULL AND sched_at IS NOT NULL
ORDER BY coalesce(sp_start, r1_start, rcept_start, notice_date), house_no LIMIT 200""")
    except DbError as e:
        print(f"  청약 공고 확인 못 함: {str(e)[:120]}", file=sys.stderr)
        return [], []
    return [r for r in rows if r["ok"]], [r["h"] for r in rows]


def mark_apt(db: Db, hs: list[str]) -> None:
    if hs:
        db.query(f"UPDATE presale SET tg_sent = (now() AT TIME ZONE 'Asia/Seoul')::date WHERE house_no IN ({', '.join(lit(h) for h in hs)});")


def _sgg(addr: str | None) -> str:
    """주소 → 시군구(화면 drawApt 의 sgg 와 같은 규칙): '경기도 용인시 처인구 …' → '용인시 처인구', '서울특별시 강동구 …' → '강동구'."""
    t = (addr or "").split()
    if len(t) > 2 and t[1].endswith("시") and t[2].endswith("구"):
        return f"{t[1]} {t[2]}"
    return t[1] if len(t) > 1 else ""


def apt_regions(db: Db) -> list[str]:
    """사이트 계획 탭에서 직접 고른 관심 지역(user_state 'v2-plan'.rg, 예: ['경기 하남시', '경기 용인시']). 없으면 [] → 관심 단지 시군구."""
    try:
        got = select(db, "SELECT v FROM user_state WHERE k = 'v2-plan'")
    except DbError:
        return []
    v = got[0]["v"] if got else None
    v = json.loads(v) if isinstance(v, str) else v
    rg = (v or {}).get("rg") if isinstance(v, dict) else None
    return [str(x) for x in rg if isinstance(x, str) and x] if isinstance(rg, list) else []


def _rg_key(addr: str | None) -> str:
    """주소 → '시·도 시군구'(화면 aptRgKey 와 같은 규칙): '경기도 용인시 처인구 …' → '경기 용인시 처인구'. 시·도를 붙여 '서울 중구'·'인천 중구'를 가름."""
    t = (addr or "").split()
    g = _sgg(addr)
    if not g:
        return ""
    sd = next((x for x in ("서울", "경기", "인천") if t[0].startswith(x)), t[0][:2])
    return f"{sd} {g}"


def apt_lines(rows: list[dict], seqs: list[str], ag: int, today: date, picked: list[str] | None = None) -> list[str]:
    """⭐ = 관심 지역: 사이트에서 직접 고른 목록(picked, 2026-12-12 사용자), 없으면 관심 단지(♡)가 있는 시군구.
    '경기 용인시'처럼 시 전체를 고르면 그 시의 구 모두. 관심 지역 이름은 텔레그램(사용자 본인)에만 — 로그에는 안 찍는다.
    자격(무주택·소득·가점)은 판단하지 않음 — 생애최초 특공 세대수는 공고 숫자 그대로."""
    if not rows:
        return []
    mine = set(picked or []) or {REGIONS.get(s.split("-")[0], "") for s in seqs if "-" in s} - {""}
    md = lambda d: d[5:].replace("-", ".")
    rng = lambda a, b: md(a) + (("~" + (b[8:] if b[:7] == a[:7] else md(b))) if b and b != a else "")
    t = today.isoformat()
    out = []
    for r in rows:
        r["g"], k = _sgg(r["ad"]), _rg_key(r["ad"])
        r["star"] = bool(k) and any(m == k or k.startswith(m + " ") or m.startswith(k + " ") for m in mine)
    rows = sorted(rows, key=lambda r: (not r["star"], not (r["lf"] or 0) > 0))   # 관심 지역 → 생애최초 특공 있는 곳 → 일정 순
    for r in rows[:APT_MAX]:
        u = r["u"] or ""
        nm = html.escape(r["nm"])
        nm = f'<a href="{html.escape(u)}">{nm}</a>' if re.match(r"^https://(www\.)?applyhome\.co\.kr/", u) else nm
        pa, ob = (84, 59) if ag == 84 else (59, 84)
        p, alt = (r["p84"], r["p59"]) if pa == 84 else (r["p59"], r["p84"])
        px = f"{pa}형 <b>{eok(p)}</b>" if p else f"{ob}형 {eok(alt)}" if alt else f"{pa}형 없음"
        lf = r["lf"]
        sp = f" · 생애최초 특공 <b>{lf}세대</b>" if lf and lf > 0 else " · 생애최초 특공 없음" if lf == 0 else ""
        sched = " · ".join(x for x in [f"특공 {rng(r['ss'], r['se'])}" if r["ss"] else f"접수 {rng(r['cs'], r['ce'])}" if r["cs"] else "",
                                         f"1순위 {md(r['rs'])}" if r["rs"] else "", f"발표 {md(r['w'])}" if r["w"] else ""] if x)
        nxt = next((d for d, end in ((r["ss"], r["se"]), (None if r["ss"] else r["cs"], r["ce"]), (r["rs"], r["re"])) if d and (end or d) >= t), None)
        dd = "" if not nxt else " · 오늘" if nxt == t else f" · D-{(date.fromisoformat(nxt) - today).days}" if nxt > t else ""
        out.append("")   # 2026-12-12 사용자: 폰에서 빽빽함 → 공고마다 빈 줄
        out.append(f"{'⭐' if r['star'] else '▪️'} {nm} · {html.escape(r['g'])}" + (f" · {html.escape(r['ty'])}" if r["ty"] else ""))
        out.append(f"   {px}{sp}")
        out.append(f"   {sched or '일정은 공고문 확인'}{dd}")
    k = sum(r["star"] for r in rows)
    head = f"🏢 <b>새 청약 공고 {len(rows)}건</b>" + (f" · ⭐관심 지역 {k}건" if k else "")
    tail = [f"… 외 {len(rows) - APT_MAX}건(사이트 계획 탭)"] if len(rows) > APT_MAX else []
    return [head, *out, "", *tail, "자격·가점은 공고문에서 확인"]


OPS_SEEN = "ops_seen"   # user_state: 마지막으로 실패를 알린 때(UTC ISO)


DOWN_HOLD, DOWN_LOOK = timedelta(hours=20), timedelta(days=3)   # 🔧 상대 서버 무응답은 스무 시간 넘게 이어질 때만, 사흘 앞까지 본다


def down_line(runs: list[dict], since: datetime, now: datetime) -> str | None:
    """상대 서버 무응답으로 아직 못 받은 한 작업 → 알릴 줄. 그날 안에 다시 받으면 알리지 않고, 하루 가까이 이어지면 하루 한 번.
    2027-01-01 사용자: 아침 실패·낮 다시 받기 실패가 모두 알림으로 와서 고칠 것 없는 알림이 하루에 두 번 왔다."""
    first = min(r["at"] for r in runs)
    n = lambda t: (t - first - DOWN_HOLD) // timedelta(days=1)
    if now - first < DOWN_HOLD or n(now) == n(since):
        return None
    r = runs[-1]
    return f"{'⚠️' if r['important'] else '▫️'} {r['label']} 하루째 못 받음 · {first.astimezone(KST):%m/%d %H:%M}부터 · 상대 서버 무응답"


def ops_lines(db: Db, now: datetime | None = None) -> tuple[list[str], str | None]:
    """지난번 알린 뒤 실패한 자동 작업(collector/ops.py). (줄들, 이번에 저장할 시각). Actions 밖·API 실패면 ([], None)."""
    from collector import ops
    now = now or datetime.now(ZoneInfo("UTC"))
    got = select(db, f"SELECT v #>> '{{}}' v FROM user_state WHERE k = {lit(OPS_SEEN)}")
    try:
        since = datetime.fromisoformat(got[0]["v"]) if got and got[0]["v"] else ops.default_since(now)
        runs = ops.failures(min(since, now - DOWN_LOOK))   # 그 뒤에 성공한 작업은 빠져서 온다
    except (ops.OpsError, ValueError) as e:
        print(f"  작업 실패 확인 못 함: {e}", file=sys.stderr)
        return [], None
    if runs is None:
        return [], None
    down: dict[str, list[dict]] = {}
    for r in runs:
        if r["step"] == ops.DOWN_STEP:
            down.setdefault(r["name"], []).append(r)
    dl = [x for v in down.values() if (x := down_line(v, since, now))]
    runs = [r for r in runs if r["step"] != ops.DOWN_STEP and r["at"] > since]
    # 2026-12-30: 다시 받는 중인 것은 빼고, 다음 알림이 그 결과부터 보게 저장 시각을 다시 받기 시작 직전으로 되돌린다. 같은 작업은 한 줄로
    wait = [r["retry_at"] for r in runs if r.get("retry_at")]
    if wait:
        now = min(now, min(wait) - timedelta(seconds=1))
    last, times = {}, {}
    for r in runs:
        if not r.get("retry_at"):
            last[r["name"]] = r
            times[r["name"]] = times.get(r["name"], 0) + 1
    runs = list(last.values())
    lines = [f"{'⚠️' if r['important'] else '▫️'} {r['label']} 실패 · {r['at'].astimezone(KST):%m/%d %H:%M}" + (f" · {html.escape(r['step'])}" if r["step"] else "")
             + (f" · {times[r['name']]}번" if times[r["name"]] > 1 else "") for r in runs]
    head = [f"🛠️ <b>자동 작업 실패 {len(runs)}건</b>(Claude 에게 '실패 확인')", *lines] if lines else []
    return head + ([*dl, "고칠 것은 없어요. 서버가 돌아오면 자동으로 받아요."] if dl else []), now.isoformat()


def mark_ops(db: Db, at: str | None) -> None:
    if at:
        db.query(f"INSERT INTO user_state (k, v) VALUES ({lit(OPS_SEEN)}, to_jsonb({lit(at)}::text)) ON CONFLICT (k) DO UPDATE SET v = EXCLUDED.v, updated_at = now();")


def apt_only(db: Db, apt_out: list) -> str | None:
    """청약 공고만 한 번(notify.yml mode apt — 2026-12-12 사용자: 알림 켤 때 '알림 끝' 처리한 지금 열린 공고도 한 번 받기.
    운영 DB 에서 그 공고들 tg_sent 를 비운 뒤 돌린다). 보낸 뒤 daily 와 같이 tg_sent."""
    ap, hs = apt_new(db)
    apt_out.extend(hs)
    if not ap:
        return None
    url = site(db)
    return "\n".join(apt_lines(ap, watch(db), my_area(db), datetime.now(KST).date(), apt_regions(db)) + ([f"\n{url}"] if url else []))


def daily(db: Db, ops_out: list | None = None, apt_out: list | None = None, days: int = 1, buy_out: list | None = None) -> str | None:
    seqs = watch(db)
    rows, mb, rd = deals(db, seqs, days), db_mb(db), redev_changes(db, seqs)
    ap, ap_hs = apt_new(db)
    if apt_out is not None:
        apt_out.extend(ap_hs)
    warn = [f"⚠️ DB {mb}MB / 500MB — 정리가 필요합니다(Claude 에게 'DB 정리')"] if mb >= DB_WARN_MB else []
    op, at = ops_lines(db)
    if ops_out is not None:
        ops_out.append(at)
    warn += op
    buy = buyval.daily(db, days, eok, buy_out)   # 2026-12-30 사용자: 볼 값에 닿은 거래·호가를 맨 위에
    if not rows and not warn and not rd and not ap and not buy:
        return None
    url = site(db)
    # 2026-11-12 사용자: 사이트에서 고른 평형(59㎡) 거래만 한 줄씩, 다른 평형은 맨 아래 한 줄 요약(신고가·급매 표시는 남김)
    ag = my_area(db)
    lo, hi = BANDS[ag]
    mine = [r for r in rows if lo <= float(r["area_m2"]) < hi]
    other = [r for r in rows if not lo <= float(r["area_m2"]) < hi]
    # 급매가 있으면 제목에 먼저(2026-10-28 사용자 요청: 관심 단지 급매 실거래는 바로 눈에)
    nq = sum("🔻급매" in tag(r) for r in mine)
    head = ([f"🔔 <b>관심 단지 {ag}㎡ 새 거래 {len(mine)}건</b>" + (f" · 🔻<b>급매 {nq}건</b>" if nq else ""), *deal_lines(mine)] if mine
            else [f"🔔 <b>관심 단지 새 거래</b> ({ag}㎡ 없음)"] if other else [])
    if other:
        head.append("↪️ 다른 평형: " + " · ".join(f"{html.escape(r['apt_name'])} {float(r['area_m2']):.0f}㎡ {eok(r['price_10k'])}{tag(r)}" for r in other[:3])
                    + (f" 외 {len(other) - 3}건" if len(other) > 3 else ""))
    if rd:
        head += [f"🏗️ <b>주변 정비구역 단계 변화 {len(rd)}곳</b>"] + [
            f"{'⏫' if (r['stage_no'] or 0) > (r['prev_no'] or 0) else '🔁'} {html.escape(r['zone_nm'])}({html.escape(r['biz_type'] or '')}) "
            f"{html.escape(r['prev'])} → <b>{html.escape(r['stage'])}</b> · {html.escape(r['near_name'] or '')} 근처" for r in rd]
    if ap:
        head += ([""] if head else []) + apt_lines(ap, seqs, ag, datetime.now(KST).date(), apt_regions(db))
    return "\n".join(warn + buy + head + ([f"\n{url}"] if url and (rows or rd or ap or buy) else []))


def my_area(db: Db) -> int:
    """사이트에서 고른 평형(user_state 'v2-area', 상세·관심 탭 84/59 버튼). 2026-11-11 사용자: 59㎡ 를 골랐는데 텔레그램은 84㎡ 고정이었음."""
    got = select(db, "SELECT v FROM user_state WHERE k = 'v2-area'")
    v = got[0]["v"] if got else None
    try:
        v = int(json.loads(v) if isinstance(v, str) and v.startswith('"') else v)
    except (TypeError, ValueError):
        v = 84
    return v if v in BANDS else 84


BANDS = {84: (75, 100), 59: (50, 70)}   # 평형 → 전용㎡ 범위(최근 거래가·저장 호가 고를 때). 84 는 예전 그대로


def _fband(x: dict) -> str:
    f, t = str(x.get("fl") or ""), x.get("tot") or 0
    if f in ("저", "중", "고") or not f.isdigit() or not t:
        return f
    r = int(f) / float(t)
    return "저" if r <= 1 / 3 else "중" if r <= 2 / 3 else "고"


def ask_one(rows: list[dict]) -> list[dict]:
    """같은 집을 중개사 여러 곳이 올린 것은 한 번만(2026-12-28 사용자, 사이트 askOne 과 같은 규칙): 거래 종류·값·면적·층·동이 모두 같으면 한 집."""
    return list({(x.get("t"), x["p"], x.get("ex"), x.get("fl") or "", x.get("dong") or ""): x for x in rows}.values())


def ask_diff(prev: list[dict], now: list[dict]) -> dict[str, int]:
    """지난 저장 대비 매물 변화(사이트 상세 탭 호가 카드와 같은 규칙, 2026-11-11 사용자 결정 B안).
    같은 동·전체 층·층 구간(저·중·고)·전용(정수 ㎡) = 같은 매물. 같은 가격은 먼저 그대로로 지우고, 남은 것은 싼 것끼리 짝."""
    key = lambda x: (x.get("dong") or "", x.get("tot") or "", _fband(x), int(float(x["ex"])))
    old: dict = {}
    cur: dict = {}
    for x in prev:
        old.setdefault(key(x), []).append(x["p"])
    for x in now:
        cur.setdefault(key(x), []).append(x["p"])
    out = {"dn": 0, "up": 0, "new": 0, "gone": 0}
    for k in set(old) | set(cur):
        o, c = sorted(old.get(k, [])), sorted(cur.get(k, []))
        rest = []
        for p in c:
            if p in o:
                o.remove(p)
            else:
                rest.append(p)
        for i, p in enumerate(rest):
            if i >= len(o):
                out["new"] += 1
            elif p < o[i]:
                out["dn"] += 1
            else:
                out["up"] += 1
        out["gone"] += max(0, len(o) - len(rest))
    return out


def watch_info(db: Db, seqs: list[str], save: bool = False, ag: int = 84) -> dict[str, dict]:
    """관심 단지별 이름·가격(ag㎡ 기준 시세, 없으면 최근 거래가)·저장 호가(ag㎡대, 최근 두 번). ag = my_area()."""
    lo, hi = BANDS[ag]
    if not seqs:
        return {}
    ins = ", ".join(lit(s) for s in seqs)
    names = {r["s"]: r["n"] for r in select(db, f"""SELECT c.apt_seq s, coalesce(CASE WHEN extract(year FROM k.use_date) > c.build_year + 10 THEN k.kapt_name END, c.apt_name) n
      FROM complexes c LEFT JOIN kapt_complexes k USING (kapt_code) WHERE c.apt_seq IN ({ins})
      UNION ALL SELECT pc_seq, apt_name FROM presale_complexes WHERE pc_seq IN ({ins})""")}
    refs = {}
    for r in select(db, f"SELECT apt_seq s, area_group ag, ref_10k p FROM complex_metrics WHERE apt_seq IN ({ins}) AND ref_10k IS NOT NULL ORDER BY abs(area_group - {int(ag)})"):
        refs.setdefault(r["s"], (r["ag"], r["p"]))
    # 지난주 기준 시세: 금요일마다 jeonse_lines 가 metric_snap 에 쌓은 값(6~13일 전) — 2026-10-27 사용자 요청 '지난주 대비'
    today = datetime.now(KST).date()
    prev = {(r["s"], r["ag"]): r["p"] for r in select(db, f"""SELECT DISTINCT ON (apt_seq, area_group) apt_seq s, area_group ag, ref_10k p FROM metric_snap
      WHERE apt_seq IN ({ins}) AND ref_10k IS NOT NULL AND asof BETWEEN {lit(today)}::date - 13 AND {lit(today)}::date - 6 ORDER BY apt_seq, area_group, asof DESC""")}
    if save and refs:   # 보여 주는 평형(ag㎡에 가장 가까운) 그대로 쌓는다(전세 신호는 84·59 만이라 따로)
        db.query("INSERT INTO metric_snap (apt_seq, area_group, asof, ref_10k) VALUES " + ", ".join(f"({lit(k)}, {ag}, {lit(today)}, {p})" for k, (ag, p) in refs.items())
                 + " ON CONFLICT (apt_seq, area_group, asof) DO UPDATE SET ref_10k = EXCLUDED.ref_10k;")
    last = {r["s"]: r for r in select(db, f"""SELECT DISTINCT ON (s) s, ag, p, k, d FROM (
      SELECT apt_seq s, area_group ag, price_10k p, '매매' k, contract_date d FROM deals WHERE apt_seq IN ({ins}) AND NOT is_cancelled AND area_group >= {lo} AND area_group < {hi}
      UNION ALL SELECT coalesce(apt_seq, pc_seq), area_group, price_10k, kind, contract_date FROM right_deals
        WHERE (apt_seq IN ({ins}) OR pc_seq IN ({ins})) AND NOT is_cancelled AND area_group >= {lo} AND area_group < {hi}) x ORDER BY s, d DESC""")}
    got = select(db, "SELECT v FROM user_state WHERE k = 'v2-naver'")
    asks = got[0]["v"] if got else {}
    asks = (json.loads(asks) if isinstance(asks, str) else asks) or {}
    week_ago = (datetime.now(KST).date() - timedelta(days=7)).isoformat()
    out = {}
    for s in seqs:
        px_moved = False
        if s in refs:
            px = f"{refs[s][0]}㎡ 기준 {eok(refs[s][1])}"
            p0 = prev.get((s, refs[s][0]))
            if p0 and p0 != refs[s][1]:
                d = refs[s][1] - p0
                px += f" (지난주 {'+' if d > 0 else '−'}{eok(abs(d))})"
                px_moved = abs(d) / p0 >= PX_MOVE
        elif s in last:
            px = f"최근 {last[s]['k']} {eok(last[s]['p'])}"
        else:
            px = "거래 없음"
        ask, moved = "", False
        dates = sorted(asks.get(s, {}))
        if dates:
            rows_of = lambda d: ask_one([x for x in asks[s][d] if x.get("t") == "매매" and x.get("ex") and lo <= float(x["ex"]) < hi])
            cnt = lambda d: sorted(x["p"] for x in rows_of(d))
            now = cnt(dates[-1])
            if now:
                diff = len(now) - len(cnt(dates[-2])) if len(dates) > 1 else 0
                ad = ask_diff(rows_of(dates[-2]), rows_of(dates[-1])) if len(dates) > 1 else {"dn": 0, "new": 0}
                ask = f"🏷️ {ag}㎡ 호가 {len(now)}개 · 중간 {eok(now[(len(now) - 1) // 2])}" + (f" ({'+' if diff > 0 else ''}{diff}개)" if diff else "") + f" · {dates[-1][5:].replace('-', '/')} 저장"
                if ad["dn"] or ad["new"]:   # 2026-11-11 사용자 요청: 가격 내린 매물(지난 저장 대비)
                    ask += "\n   " + " · ".join(t for t in ((f"🔻 가격 내린 매물 {ad['dn']}건" if ad["dn"] else ""), (f"신규 {ad['new']}건" if ad["new"] else "")) if t)
                moved = (diff != 0 or ad["dn"] > 0) and dates[-1] >= week_ago
        out[s] = {"name": names.get(s, s), "px": px, "ask": ask, "ask_moved": moved, "px_moved": px_moved, "ask_last": dates[-1] if dates else None}
    return out


def short_deal(r: dict) -> str:
    return (f"   🧾 {float(r['area_m2']):.0f}㎡ {r['floor']}층 <b>{eok(r['price_10k'])}</b>{tag(r)} · {r['cd'][5:].replace('-', '/')}"
            + (" · 직거래" if r["deal_type"] == "직거래" else "") + (f" · {r['kind']}" if r.get("kind") else ""))


RATIO_MOVE = 3.0   # 🔧 4주 전세가율 변화 알림 기준(%p). 책에 수치 없음


def jeonse_lines(db: Db, seqs: list[str], names: dict[str, str], today, save: bool = True, ag: int = 84) -> list[str]:
    """관심 단지 전세 신호만: 📖 전세가율 정상 범위 밖·80% 초과(p.152), 역전세(지금 전세 < 2년 전, 대비금 10%, p.153), 🔧 4주 전세가율 ±3%p.
    고른 평형(ag, 없으면 84·59 중 다른 쪽) 한 평형. 이번 값을 metric_snap 에 쌓는다."""
    if not seqs:
        return []
    ins = ", ".join(lit(s) for s in seqs)
    rows = {}
    for r in select(db, f"""SELECT apt_seq s, area_group ag, ref_10k, jeonse_10k, jeonse_ratio::float ratio, band_lo::float lo, band_hi::float hi, reverse_risk rr,
      jeonse_24m_10k j24, reserve_10k rs, jeonse_src = '신규' AND jeonse_n >= 3 AS ok FROM complex_metrics WHERE apt_seq IN ({ins}) AND area_group IN (84, 85, 59, 60) AND jeonse_10k IS NOT NULL
      ORDER BY apt_seq, CASE WHEN area_group IN ({int(ag)}, {int(ag) + 1}) THEN 0 ELSE 1 END, jeonse_n DESC NULLS LAST"""):
        if not r["ok"]:   # 새 계약 3건 미만(🔧)이면 전세가율을 판정하지도 쌓지도 않는다(화면 '자료 적음', 2026-12-26)
            r["ratio"] = None
        rows.setdefault(r["s"], r)
    if rows and save:
        db.query("INSERT INTO metric_snap (apt_seq, area_group, asof, ref_10k, jeonse_10k, jeonse_ratio) VALUES "
                 + ", ".join(f"({lit(r['s'])}, {r['ag']}, {lit(today)}, {lit(r['ref_10k'])}, {lit(r['jeonse_10k'])}, {lit(r['ratio'])})" for r in rows.values())
                 + " ON CONFLICT (apt_seq, area_group, asof) DO UPDATE SET ref_10k = EXCLUDED.ref_10k, jeonse_10k = EXCLUDED.jeonse_10k, jeonse_ratio = EXCLUDED.jeonse_ratio;")
    old = {(r["s"], r["ag"]): r["ratio"] for r in select(db, f"""SELECT DISTINCT ON (apt_seq, area_group) apt_seq s, area_group ag, jeonse_ratio::float ratio
      FROM metric_snap WHERE apt_seq IN ({ins}) AND asof <= {lit(today)}::date - 28
        AND asof >= '2026-12-26'   -- 그날 전세 계산이 바뀌어 그 전 값과는 비교하지 않는다(가짜 '4주 전 대비' 알림 방지)
      ORDER BY apt_seq, area_group, asof DESC""")}
    out = []
    for s in seqs:
        r = rows.get(s)
        if not r:
            continue
        sig = []
        if r["ratio"] is not None and r["ratio"] > 80:
            sig.append(f"⚠️ 전세가율 {r['ratio']:.0f}%(80% 초과)")
        elif r["ratio"] is not None and r["lo"] is not None and not (r["lo"] <= r["ratio"] <= r["hi"]):
            sig.append(f"전세가율 {r['ratio']:.0f}% · 정상 {r['lo']:.0f}~{r['hi']:.0f}%보다 {'높음' if r['ratio'] > r['hi'] else '낮음'}")
        o = old.get((s, r["ag"]))
        if o is not None and r["ratio"] is not None and abs(r["ratio"] - o) >= RATIO_MOVE:
            sig.append(f"{'📈' if r['ratio'] > o else '📉'} 4주 전 {o:.0f}% → {r['ratio']:.0f}%")
        if r["rr"]:
            sig.append(f"🚨 역전세: 지금 {eok(r['jeonse_10k'])} &lt; 2년 전 {eok(r['j24'])} · 대비금 {eok(r['rs'])}")
        if sig:
            out.append(f"▪️ <b>{html.escape(names.get(s, s))}</b> {r['ag']}㎡ · " + " · ".join(sig))
    return out


def ipju_lines(db: Db, seqs: list[str], names: dict[str, str]) -> list[str]:
    """관심 단지 생활권의 6개월 🔧 안 입주(한국부동산원 입주예정물량, 📖 입주장 → 전세 하락 p.153~154). 같은 생활권 단지는 한 줄로 묶음."""
    if not seqs:
        return []
    ins = ", ".join(lit(s) for s in seqs)
    rows = select(db, f"""SELECT c.apt_seq s, p.name, p.households h, p.move_in_ym ym FROM complexes c JOIN ipju_plan p ON p.lifezone_id = c.lifezone_id
      WHERE c.apt_seq IN ({ins}) AND p.move_in_ym BETWEEN to_char(now() AT TIME ZONE 'Asia/Seoul', 'YYYYMM')
        AND to_char((now() AT TIME ZONE 'Asia/Seoul') + interval '5 months', 'YYYYMM') ORDER BY p.move_in_ym, p.households DESC""")
    by: dict[tuple, list[str]] = {}
    for s in seqs:
        mine = [r for r in rows if r["s"] == s and r["name"].replace(" ", "") != names.get(s, "").replace(" ", "")]
        if mine:
            key = tuple((r["name"], r["ym"]) for r in mine)
            by.setdefault(key, []).append(s)
    out = []
    for key, ss in by.items():
        rs = [r for r in rows if r["s"] == ss[0] and (r["name"], r["ym"]) in key]
        out.append(f"▪️ {', '.join(html.escape(names.get(s, s)) for s in ss)}: " + ", ".join(
            f"{html.escape(r['name'])} {int(r['h']):,}세대({r['ym'][4:].lstrip('0')}월)" for r in rs[:3]) + (f" 외 {len(rs) - 3}곳" if len(rs) > 3 else ""))
    return out


PX_MOVE = 0.01   # 🔧 기준 시세가 지난주보다 1% 넘게 바뀌면 주간 요약에 그 단지를 보여 줌
ASK_STALE_DAYS = 14   # 이보다 오래 호가를 안 저장한 관심 단지는 주간 요약에서 챙김(매물 수 흐름이 끊기지 않게, 2026-10-26 사용자 요청)


def ask_reminder(info: dict[str, dict], seqs: list[str], today) -> list[str]:
    old = [(s, info[s]["ask_last"]) for s in seqs if info[s]["ask_last"] and (today - date.fromisoformat(info[s]["ask_last"])).days > ASK_STALE_DAYS]
    never = [s for s in seqs if not info[s]["ask_last"]]
    if not old and not never:
        return []
    out = [f"\n📝 <b>호가 저장 챙기기</b>(네이버 부동산 단지 화면에서 북마크, 주 1회면 충분)"]
    if old:
        out.append("   " + " · ".join(f"{html.escape(info[s]['name'])} {d[5:].replace('-', '/')}" for s, d in sorted(old, key=lambda x: x[1])) + f" ({ASK_STALE_DAYS}일 넘음)")
    if never:
        nm = [html.escape(info[s]["name"]) for s in never]
        out.append(f"   저장한 적 없음 {len(never)}곳: " + " · ".join(nm[:5]) + (f" 외 {len(nm) - 5}곳" if len(nm) > 5 else ""))
    return out


FLOWASK_SENT = "flowask_sent"   # user_state: 대장 호가 저장 알림을 마지막으로 보낸 날(KST, YYYY-MM-DD)
FLOW_ASK_DAYS = 12   # 흐름 칸 대장 단지 호가는 2주마다 저장(2026-11-30 사용자). 12-04: 13일이면 토요일 저장 뒤 3주째에 와서 12일로. 토요일에 마지막 저장이 이보다 오래된 곳이 있으면 알림 🔧


def flow_ask(db: Db, today=None) -> str | None:
    """흐름 칸 '호가 저장할 단지'(동네마다 대장 1곳, collector/flow.py GROUPS 첫 단지) 중 저장할 때가 된 곳. 없으면 None(안 보냄)."""
    from collector.flow import GROUPS
    today = today or datetime.now(KST).date()
    # 2026-12-14: 토요일 일정이 GitHub 지연으로 일요일 0시에 돌아 조용한 시간에 막힘 → 토·일 여러 번 돌고, 보낸 뒤 6일은 다시 안 보냄
    m = select(db, f"SELECT v #>> '{{}}' AS v FROM user_state WHERE k = {lit(FLOWASK_SENT)}")
    sent = (m[0].get("v") if m else None) or ""
    if len(sent) == 10 and (today - date.fromisoformat(sent)).days < 6:
        return None
    reps = [(g[0], g[5][0]) for g in GROUPS]
    got = select(db, "SELECT v FROM user_state WHERE k = 'v2-naver'")
    v = got[0]["v"] if got else {}
    nv = (json.loads(v) if isinstance(v, str) else v) or {}
    names = {r["s"]: r["n"] for r in select(db, "SELECT apt_seq s, apt_name n FROM complexes WHERE apt_seq IN (" + ", ".join(lit(s) for _, s in reps) + ")")}
    due = []
    for dong, s in reps:
        ds = sorted((nv.get(s) or {}).keys())
        last = ds[-1] if ds else None
        if not last or (today - date.fromisoformat(last)).days >= FLOW_ASK_DAYS:
            due.append((dong, s, last))
    if not due:
        return None
    nm = lambda s: html.escape(names.get(s, s).split("(")[0])
    out = [f"📝 <b>대장 호가 저장할 때예요</b> · {len(due)}/{len(reps)}곳 (2주마다)"]
    out += [f"▪️ {dong} {nm(s)} · " + (f"{last[5:].replace('-', '/')} 저장" if last else "처음") for dong, s, last in sorted(due, key=lambda x: x[2] or "")]
    out.append("\n시장 → 흐름 → 호가 → '호가 저장할 단지'에서 열기 → 네이버에서 북마크")
    url = site(db)
    if url:
        out.append(f"🔗 {url}")
    return "\n".join(out)


def check_lines(db: Db, today) -> list[str]:
    """손 관리 사실 교차 확인(collector/provenance.py, 2026-11-10 사용자 요청): 신도시 손 값 ↔ 청약홈 공고 첫 입주, 진행 중 사업 재확인."""
    out = []
    sql = presale_sql()
    if sql:
        out += [f"🔀 {html.escape(m)} → collector/newtowns.py 고치기" for m in mismatches(presale_rows(select(db, sql)))]
    live = [(f"{p.name}" + (" (출처 1곳)" if grade(p.sources) == "D" else ""), p.checked) for p in PROJECTS if p.status not in ("개통", "취소")]
    live += [(f"{t.name}" + (" (출처 1곳)" if grade(t.sources) == "D" else ""), t.checked) for t in NEWTOWNS]
    live += [(f"{p.name} 약속", p.checked) for p in PROMISES]
    old = stale(live, today)
    if old:
        out.append(f"🔎 다시 확인({STALE_DAYS}일 지남): " + ", ".join(f"{html.escape(n)} {c:%m/%d}" for n, c in old[:6]) + (f" 외 {len(old) - 6}곳" if len(old) > 6 else ""))
    late = promise_overdue(today)
    if late:
        out.append("🏗️ 공급 약속 기한 지남 → 확인 뒤 collector/promises.py 고치기: " + ", ".join(html.escape(x) for x in late[:4]))
    # 2026-12-11: 만료일이 지났는데 UPCOMING 에 남은 일정 = 연장·해제 발표를 policy.py 에 아직 안 넣음(구역이 계속 '지금 유효'로 보임)
    due = [u for u in UPCOMING if u[0] < today]
    if due:
        out.append("📅 정책 일정 지남 → 연장·해제 확인 뒤 collector/policy.py 고치기: " + ", ".join(f"{d:%m/%d} {html.escape(t[:30])}" for d, _, t, _ in due[:4]))
    return out


def remodel_check_lines(db: Db) -> list[str]:
    """금요일 🧾: 2010년 이전 준공 관심 단지인데 정비 단계 기록(손 관리·자동·정비구역)이 없는 곳(2026-11-15)."""
    out = []
    try:   # 정비 진행 현황(2026-11-15 사용자): 2010년 이전 준공 관심 단지인데 손 관리 단계·자동 단계·정비구역 연결이 모두 없는 곳
        from collector import remodel as RM
        seqs = watch(db)
        if seqs:
            q = ", ".join(lit(s) for s in seqs)
            done = {r["apt_seq"] for r in select(db, f"SELECT apt_seq FROM complex_redev WHERE apt_seq IN ({q}) UNION SELECT apt_seq FROM remodel_auto WHERE apt_seq IN ({q})")}
            need = [r["apt_name"] + f"({r['build_year']})" for r in select(db, f"SELECT apt_seq, apt_name, build_year FROM complexes WHERE apt_seq IN ({q}) AND build_year <= {RM.OLD_YEAR} ORDER BY build_year")
                    if r["apt_seq"] not in done and r["apt_seq"] not in RM.REMODELS and r["apt_seq"] not in RM.CHECKED_NONE]
            if need:
                out.append("🔍 정비 단계 확인 필요(손 관리 기록 없음): " + ", ".join(html.escape(n, quote=False) for n in need[:6]) + (f" 외 {len(need) - 6}곳" if len(need) > 6 else ""))
    except (DbError, KeyError, TypeError):
        pass
    return out


def remodel_lines(db: Db, seqs: list[str], names: dict[str, str]) -> list[str]:
    """이번 주(7일) 기사 제목으로 자동으로 올린 재건축·리모델링 단계(jobs/remodel.py, 2026-11-15 사용자 요청). 텔레그램 '빼줘' 답장이 이 줄('🏗️ 이름: 단계')을 읽는다."""
    try:
        rows = select(db, "SELECT a.apt_seq, a.stage, a.first_date::text d, a.n_press n, c.apt_name FROM remodel_auto a LEFT JOIN complexes c USING (apt_seq) "
                      "WHERE a.status = 'auto' AND a.detected_at > now() - interval '7 days' ORDER BY a.first_date")
    except DbError:
        return []
    return [f"🏗️ {html.escape(names.get(r['apt_seq']) or r['apt_name'] or r['apt_seq'], quote=False)}: {r['stage']} · {r['d'][5:].replace('-', '/')} 언론사 {r['n']}곳"
            for r in rows]


def health_line(db: Db, today) -> str:
    """주간 요약 끝줄: 배포 전 자료 점검(jobs/data_check.py)이 살아 있는지. 점검이 멈춘 것도 알 수 있게(2026-12-26)."""
    got = select(db, "SELECT v->>'at' AS at, (SELECT count(*) FROM jsonb_object_keys(coalesce(v->'open', '{}'::jsonb))) AS n FROM user_state WHERE k = 'data_seen'")
    at = date.fromisoformat(got[0]["at"]) if got and got[0].get("at") else None
    if at is None or (today - at).days > 3:
        return "🩺 자료 자동 점검이 멈췄어요" + (f"(마지막 {at:%m/%d})" if at else "")
    n = int(got[0]["n"] or 0)
    return f"🩺 자료 점검 {at:%m/%d}: " + (f"안 풀린 이상 {n}건" if n else "이상 없음")


def weekly(db: Db, save: bool = True) -> str:
    """금요일 주간 요약. 관심 단지는 이번 주 신고가 있거나 저장 호가 매물 수가 바뀌었거나 기준 시세가 지난주보다 1% 🔧 넘게 바뀐 곳만(2026-10-25 사용자 요청: 줄이고 이모지)."""
    today = datetime.now(KST).date()
    out = [f"📊 <b>주간 요약</b> · {today:%m/%d}"]
    wk = select(db, """SELECT cls_id, week_date::text d, value v FROM rone_weekly WHERE stat = 'sale' AND cls_id IN (50008, 50016, 50002)
      AND week_date >= (SELECT max(week_date) FROM rone_weekly WHERE stat = 'sale') - 7 ORDER BY cls_id, week_date""")
    names = {50008: "서울", 50016: "경기", 50002: "수도권"}
    by: dict[int, list] = {}
    for r in wk:
        by.setdefault(int(r["cls_id"]), []).append(float(r["v"]))
    parts = []
    for c in (50008, 50016, 50002):
        v = by.get(c, [])
        if len(v) >= 2:
            ch = (v[-1] / v[0] - 1) * 100
            parts.append(f"{'📈' if ch > 0 else '📉' if ch < 0 else '➖'} {names[c]} {ch:+.2f}%")
    if parts:
        out.append("  ".join(parts) + f"\n<i>부동산원 {wk[-1]['d'][5:].replace('-', '/')} 주</i>")
    out += buyval.weekly(db, eok)
    seqs = watch(db)
    ag = my_area(db)
    # 2026-11-17 사용자: 주간 요약 거래 줄도 사이트에서 고른 평형만(매일 알림과 같게), 다른 평형은 맨 끝 한 줄
    lo, hi = BANDS[ag]
    rows_all = deals(db, seqs, 7)
    rows = [r for r in rows_all if lo <= float(r["area_m2"]) < hi]
    other = [r for r in rows_all if not lo <= float(r["area_m2"]) < hi]
    info = watch_info(db, seqs, save, ag)
    moved = [s for s in seqs if any(r["apt_seq"] == s for r in rows) or info[s]["ask_moved"] or info[s]["px_moved"]]
    if not seqs:
        out.append("\n🏠 관심 단지가 없습니다(웹에서 ♡)")
    else:
        out.append(f"\n🏠 <b>관심 단지 움직임</b> · {len(seqs)}곳 중 {len(moved)}곳")
        for s in moved:
            i, mine = info[s], [r for r in rows if r["apt_seq"] == s]
            out.append(f"\n▪️ <b>{html.escape(i['name'])}</b> · {i['px']}")
            out += [short_deal(r) for r in mine[:5]] + ([f"   … 외 {len(mine) - 5}건"] if len(mine) > 5 else [])
            if i["ask"]:
                out.append("   " + i["ask"])
        if other:
            out.append(f"\n↪️ 다른 평형 거래 {len(other)}건: " + " · ".join(f"{html.escape(r['apt_name'])} {float(r['area_m2']):.0f}㎡ {eok(r['price_10k'])}" for r in other[:3])
                       + (f" 외 {len(other) - 3}건" if len(other) > 3 else ""))
        quiet = len(seqs) - len(moved)
        if quiet:
            out.append(f"\n😴 나머지 {quiet}곳: 이번 주 신고·호가 변동 없음")
        out += ask_reminder(info, seqs, today)
    js = jeonse_lines(db, seqs, {k: v["name"] for k, v in info.items()}, today, save, ag)
    if js:
        out.append("\n🔑 <b>전세 신호</b>")
        out += js
    ip = ipju_lines(db, seqs, {k: v["name"] for k, v in info.items()})
    if ip:
        out.append("\n🏗️ <b>주변 입주(6개월 안, 같은 생활권)</b>")
        out += ip
    up = upcoming(today)
    pn = select(db, "SELECT kind, first_date::text d, n_press n FROM policy_news WHERE detected_at > now() - interval '7 days' AND known IS NULL ORDER BY first_date")
    if up or pn:
        out.append("\n📅 <b>정책</b>")
        out += [f"⏳ {d:%m/%d} (D-{(d - today).days}) {html.escape(t)}" for d, _, t, _ in up]
        out += [f"🆕 {r['d'][5:].replace('-', '/')} {r['kind']} 발표 후보 · 언론사 {r['n']}곳(확인 전)" for r in pn]
    rm = remodel_lines(db, seqs, {k: v["name"] for k, v in info.items()})
    if rm:
        out.append("\n🏗️ <b>정비 단계 자동 갱신</b> (틀리면 이 글에 답장 '빼줘')")
        out += rm
    ck = check_lines(db, today) + remodel_check_lines(db)
    if ck:
        out.append("\n🧾 <b>손 관리 자료 확인</b>")
        out += ck
    out.append("\n" + health_line(db, today))
    mb = db_mb(db)
    url = site(db)
    out.append(f"\n{'⚠️' if mb >= DB_WARN_MB else '💾'} DB {mb}MB/500MB" + (f"  🔗 {url}" if url else ""))
    return "\n".join(out)


# 2026-12-16 점검: GitHub 예약이 12월에 12~18시간씩 밀려 수집이 밤늦게 끝나면 알림이 조용한 시간(22~07시)에 막힘.
#   매일 알림 = '오늘 처음 본 거래'라 다음 날엔 빠졌다 → 막힌 날(DAILY_PENDING)부터 다시 모아 보냄.
#   주간 요약 = 금요일 수집 뒤에만이라 밀려서 토요일에 돌면 빠졌다 → 금~일 중 이번 주에 아직 안 보냈으면 보냄(WEEKLY_SENT).
DAILY_PENDING = "tg_daily_pending"   # user_state: 매일 알림이 막힌 첫날(KST)
WEEKLY_SENT = "tg_weekly_sent"       # user_state: 주간 요약을 마지막으로 보낸 날(KST)


def _state_date(db: Db, k: str) -> date | None:
    got = select(db, f"SELECT v #>> '{{}}' AS v FROM user_state WHERE k = {lit(k)}")
    v = (got[0].get("v") if got else None) or ""
    try:
        return date.fromisoformat(v)
    except ValueError:
        return None


def _set_date(db: Db, k: str, d: date, keep: bool = False) -> None:
    db.query(f"INSERT INTO user_state (k, v) VALUES ({lit(k)}, to_jsonb({lit(d.isoformat())}::text)) ON CONFLICT (k) DO "
             + ("NOTHING;" if keep else "UPDATE SET v = EXCLUDED.v, updated_at = now();"))


def daily_days(db: Db, today: date) -> int:
    """매일 알림 거래 기간(일). 막힌 날이 있으면 그날부터(최대 7일)."""
    p = _state_date(db, DAILY_PENDING)
    return min(7, (today - p).days + 1) if p and p < today else 1


def weekly_due(db: Db, today: date) -> bool:
    """금·토·일이고 이번 주 금요일부터 아직 주간 요약을 안 보냈으면."""
    wd = today.weekday()
    if wd < 4:
        return False
    last = _state_date(db, WEEKLY_SENT)
    return not last or last < today - timedelta(days=wd - 4)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["daily", "weekly", "weekly_due", "test", "ops", "flowask", "apt"])
    ap.add_argument("--db", choices=["api", "psql"])
    ap.add_argument("--dry", action="store_true", help="보내지 않고 글만 출력")
    a = ap.parse_args(argv)
    try:
        db = connect(a.db)
        if a.mode == "ops":   # 시험: 지난 7일 실패를 보여 주기만(보내지 않고 저장 안 함)
            from collector import ops
            runs = ops.failures(ops.default_since() - timedelta(days=6))
            print("Actions 밖" if runs is None else "\n".join(f"{r['label']} {r['at']:%m-%d %H:%M} {r['step']}" for r in runs) or "실패 없음")
            return 0
        if a.mode == "daily" and not a.dry:   # 새벽에 돈 정책 확인이 못 보낸 알림(telegram.send_or_keep)을 아침에
            try:
                n = T.flush(db)
                if n:
                    print(f"  지난 새벽에 못 보낸 알림 {n}건 보냄")
            except DbError as e:
                print(f"  못 보낸 알림 확인 실패: {e}", file=sys.stderr)
        ops_at: list = []
        apt_hs: list = []
        buy_keep: list = []
        today = datetime.now(KST).date()
        text = {"daily": lambda d: daily(d, ops_at, apt_hs, daily_days(d, today), buy_keep), "weekly": lambda d: weekly(d, save=not a.dry),
                "weekly_due": lambda d: weekly(d, save=not a.dry) if weekly_due(d, today) else None, "test": lambda _db: "house-check 알림 연결 확인 ✅", "flowask": flow_ask,
                "apt": lambda d: apt_only(d, apt_hs)}[a.mode](db)
        if not text:
            print("  보낼 것 없음")
            if a.mode == "apt" and not a.dry:
                mark_apt(db, apt_hs)
            if a.mode == "daily" and not a.dry:
                db.query(f"DELETE FROM user_state WHERE k = {lit(DAILY_PENDING)};")   # 막힌 날부터 봤는데 알릴 게 없음
                mark_redev(db)   # 관심 단지 근처 변화가 없으면 먼 구역 변화도 '알림 끝'
                mark_ops(db, ops_at[0] if ops_at else None)
                buyval.mark(db, buy_keep)
                mark_apt(db, apt_hs)   # 알릴 공고가 없을 때만 여기 옴 — 임대·접수 끝난 것 '알림 끝'
            return 0
        if a.dry:
            print(text)
            return 0
        got = T.send(db, text, force=a.mode == 'test')
        print(f"  {a.mode}: {got} ({len(text)}자)")
        if a.mode == "daily":
            if got == "sent":
                db.query(f"DELETE FROM user_state WHERE k = {lit(DAILY_PENDING)};")
            elif got == "quiet":
                _set_date(db, DAILY_PENDING, today, keep=True)   # 첫 막힌 날을 남김
        if got == "sent" and a.mode in ("weekly", "weekly_due"):
            _set_date(db, WEEKLY_SENT, today)
        if got == "sent" and a.mode == "flowask":
            db.query(f"INSERT INTO user_state (k, v) VALUES ({lit(FLOWASK_SENT)}, to_jsonb({lit(datetime.now(KST).date().isoformat())}::text)) "
                     "ON CONFLICT (k) DO UPDATE SET v = EXCLUDED.v, updated_at = now();")
        if got == "sent" and a.mode == "apt":
            mark_apt(db, apt_hs)
        if got == "sent" and a.mode == "daily":
            mark_ops(db, ops_at[0] if ops_at else None)
            mark_apt(db, apt_hs)   # 보낸 뒤에만(조용한 시간에 막히면 다음 날 다시)
            buyval.mark(db, buy_keep)
            mark_redev(db)   # 보낸 뒤에만. 관심 단지에서 먼 구역의 변화도 같이 '알림 끝'(밀리지 않게)
    except (DbError, T.TelegramError) as e:
        print(f"[notify] 실패: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
