"""시장 탭 '핵심 신호'가 바뀐 날만 텔레그램으로 (2026-12-22 사용자 '신호 알림 만들어줘'). site.yml 이 화면 배포 뒤에 부른다.

    python -m jobs.signal_alert --dir house-check          # 화면에서 읽고, 지난번 알린 것과 다르면 보냄
    python -m jobs.signal_alert --dir house-check --dry    # 글만 출력(지역 이름이 나오므로 Actions 에서는 쓰지 말 것)

보는 것: 과열신호 · 주담대 금리(보통/부담/위험) · 전환 칸(서울 + 사용자가 고른 지역, 비공개 user_state 'v2-mkregs')
        · 하락 번짐(관심 지역이 오름 → 멈춤 → 내림, 2026-12-26 사용자 '꺾임 알림 만들기').
판정은 화면(template_v2.html signals)에서 그대로 읽는다(tools/prototype/sig_read.js). 여기서는 다시 계산하지 않는다.
- 단계(조용→주의→경고, 아직→조짐→반등 신호)나 칸(하락 전환↔반등 전환)이 바뀔 때만. 켜진 수만 바뀌면 안 보냄
- 전환은 새 주간 자료(부동산원·KB)가 들어왔을 때만 비교: 급매 비중은 날마다 바뀌어 오르내릴 수 있다
- 하락 번짐도 새 주가 왔을 때만. 멈춤은 오르다 멈출 때만(내리다 4주가 플러스가 되면 '내림이 끝남'), 멈춤 → 다시 오름은 안 보냄
- 밤(22~07시)이라 못 보냈으면 기억을 고치지 않는다 → 다음 화면 갱신 때 다시
- 로그에는 개수만 찍는다(지역 이름은 비공개)
"""

from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from collector import telegram as T
from collector.db import Db, DbError, connect, lit, select

SEEN = "sig_seen"   # user_state: 마지막으로 알린 상태 {'hot': [단계, 값], 'rate': [...], 'turn': {지역: {turn, word, on, week}}, 'wave': {지역: [상태, 주]}}
READER = Path(__file__).resolve().parents[1] / "tools" / "prototype" / "sig_read.js"
RANK = {"조용": 0, "주의": 1, "경고": 2, "아직": 0, "조짐": 1, "반등 신호": 2}
HOT = {"보통": 0, "주의": 1, "과열": 2}
RATE = {"보통": 0, "부담": 1, "위험": 2}


class ReadError(Exception):
    pass


def _get(db: Db, k: str):
    got = select(db, f"SELECT v FROM user_state WHERE k = {lit(k)}")
    v = got[0]["v"] if got else None
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def read_screen(db: Db, folder: str, run=subprocess.run) -> list[dict]:
    """완성된 화면을 열어 지역마다의 판정을 읽는다. 오류 글에 지역 이름을 싣지 않는다."""
    st = {k: v for k in ("v2-mkregs", "v2-watch2") if (v := _get(db, k)) is not None}
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "st.json", Path(d) / "sig.json"
        a.write_text(json.dumps(st), encoding="utf-8")
        r = run(["node", str(READER), folder, str(a), str(b)], timeout=120)
        if r.returncode or not b.exists():
            raise ReadError(f"화면에서 신호를 못 읽음(rc={r.returncode})")
        return json.loads(b.read_text(encoding="utf-8"))


def snapshot(sig: list[dict], old: dict | None) -> dict:
    """이번에 기억할 상태. 자료가 비었거나 새 주간 자료가 없으면 지난 것을 그대로 둔다."""
    old = old or {}
    first, was = sig[0], old.get("turn") or {}
    new: dict = {"turn": {}}
    for k in ("hot", "rate"):
        x = first[k]
        new[k] = [x["word"], x["v"]] if x["word"] else old.get(k)
    for s in sig:
        k, prev = s["key"], was.get(s["key"])
        ok = s["reg"] == k and s["week"][0]            # 지수가 없어 서울로 대신 보이는 지역은 비교하지 않음
        if ok and not (prev and prev["week"] == s["week"]):
            new["turn"][k] = {x: s[x] for x in ("turn", "word", "on", "week")}
        elif prev:
            new["turn"][k] = prev
    new["wave"] = wave_state(first.get("wave"), old.get("wave"))
    return new


def wave_state(w: dict | None, was: dict | None) -> dict:
    """지역 → [오름·멈춤·내림, 주]. 못 읽었거나 지난번보다 새 주가 아니면 지난 것 그대로. 관심에서 뺀 지역은 잊는다."""
    was = was or {}
    if not w or not w.get("rows"):
        return was
    return {r["key"]: was[r["key"]] if r["key"] in was and was[r["key"]][1] >= w["week"] else [r["st"], w["week"]] for r in w["rows"]}


def wave_lines(w: dict | None, old: dict | None, new: dict) -> list[str]:
    out = []
    for r in (w or {}).get("rows") or []:
        a, b = (old or {}).get(r["key"]), new.get(r["key"])
        if not a or not b or a[0] == b[0] or b[0] != r["st"]:
            continue
        nm, g, k = html.escape(r["name"]), f"4주 {r['g']:+.2f}%", f"이번 주 {r['w']:+.2f}%"
        if b[0] == "내림":
            out.append(f"📉 <b>{nm} 집값이 내림으로 바뀜</b>\n    {g} · {k}\n    관심권 {w['of']}곳 중 {w['n']}곳이 내리는 중")
        elif a[0] == "내림":
            out.append(f"📈 <b>{nm} 내림이 끝남</b>\n    {g} · {k}")
        elif b[0] == "멈춤":
            out.append(f"⏸ <b>{nm} 상승이 멈춤</b> (아직 내림은 아님)\n    {k} · {g}")
    return out


def _day(d: str | None) -> str:
    return f"{d[5:7]}.{d[8:10]}" if d else "–"


def _rows(s: dict) -> str:
    on = [f"{html.escape(k)} {html.escape(x)}" for k, x, y in s["rows"] if y]
    if s["word"] == "경고" and s["on"] < 3 and s["trig"]:   # 2개여도 경고인 이유(화면 규칙: 2개 + 금리 트리거)
        on.append("주담대 1년 +0.5%p 넘음")
    return "켜진 것: " + " · ".join(on) if on else "켜진 것 없음"


def _step(mark: dict, a: str, b: str) -> str:
    return "⚠️" if mark.get(b, 0) > mark.get(a, 0) else "✅"


def lines(sig: list[dict], old: dict, new: dict) -> list[str]:
    out = []
    h0, h1, r0, r1 = old.get("hot"), new.get("hot"), old.get("rate"), new.get("rate")
    if h0 and h1 and h0[0] != h1[0]:
        out.append(f"{_step(HOT, h0[0], h1[0])} <b>과열신호</b> {h0[0]} → <b>{h1[0]}</b>\n    하위 지역 신고가 {h0[1]:.1f}% → {h1[1]:.1f}%")
    if r0 and r1 and r0[0] != r1[0]:
        out.append(f"{_step(RATE, r0[0], r1[0])} <b>주담대 금리</b> {r0[0]} → <b>{r1[0]}</b>\n    {r0[1]:.2f}% → {r1[1]:.2f}%")
    for s in sig:
        a, b = (old.get("turn") or {}).get(s["key"]), new["turn"].get(s["key"])
        if not a or not b or (a["turn"], a["word"]) == (b["turn"], b["word"]):
            continue
        nm = html.escape(s["name"])
        if a["turn"] != b["turn"]:
            down = b["turn"] == "반등 전환"
            out.append(f"{'📉' if down else '📈'} <b>{nm}</b> 석 달 변동이 {'마이너스' if down else '플러스'}로 바뀜\n"
                       f"    이제 {'반등' if down else '하락'} 신호를 봐요: <b>{b['word']}</b> {b['on']}/3 · {_rows(s)}")
        else:
            up = b["turn"] == "반등 전환"
            mark = ("🔼" if RANK[b["word"]] > RANK[a["word"]] else "▫️") if up else _step(RANK, a["word"], b["word"])
            out.append(f"{mark} <b>{nm} {b['turn']}</b> {a['word']} → <b>{b['word']}</b> ({b['on']}/3)\n    {_rows(s)}")
    return out + wave_lines(sig[0].get("wave"), old.get("wave"), new["wave"])


def start_text(sig: list[dict], new: dict) -> list[str]:
    out = ["🔔 <b>시장 신호 알림을 시작해요</b>", "단계가 바뀐 날만 보내요. 지금은:", ""]
    if new.get("hot"):
        out.append(f"· 과열신호 <b>{new['hot'][0]}</b> ({new['hot'][1]:.1f}%)")
    if new.get("rate"):
        out.append(f"· 주담대 금리 <b>{new['rate'][0]}</b> ({new['rate'][1]:.2f}%)")
    out += [f"· {html.escape(s['name'])} {t['turn']} <b>{t['word']}</b> ({t['on']}/3)" for s in sig if (t := new["turn"].get(s["key"]))]
    return out + [f"· {html.escape(r['name'])} 집값 <b>{r['st']}</b> (4주 {r['g']:+.2f}%)" for r in (sig[0].get("wave") or {}).get("rows") or []]


def message(sig: list[dict], old: dict | None, new: dict, url: str = "") -> tuple[str | None, int]:
    """(보낼 글 또는 None, 바뀐 수)."""
    if old:
        ch = lines(sig, old, new)
        if not ch:
            return None, 0
        out = ["📊 <b>시장 신호가 바뀌었어요</b>", "", *ch]
    else:
        ch, out = [], start_text(sig, new)
    out += ["", f"부동산원 {_day(sig[0]['week'][0])} · KB {_day(sig[0]['week'][1])} 주 기준"]
    return "\n".join(out + ([url] if url else [])), len(ch)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="build_v2 --web 결과 폴더")
    ap.add_argument("--db", choices=["api", "psql"])
    ap.add_argument("--dry", action="store_true", help="보내지도 저장하지도 않고 글만(지역 이름이 나옴)")
    a = ap.parse_args(argv)
    if a.dry and os.environ.get("GITHUB_ACTIONS"):
        print("[signal_alert] Actions 에서는 --dry 를 쓰지 않음(지역 이름이 로그에 남음)", file=sys.stderr)
        return 1
    try:
        db = connect(a.db)
        old = _get(db, SEEN)
        sig = read_screen(db, a.dir)
        new = snapshot(sig, old)
        url = _get(db, "site_url")
        text, n = message(sig, old, new, url if isinstance(url, str) else "")
        if a.dry:
            print(text or "바뀐 것 없음")
            return 0
        got = T.send(db, text) if text else "none"
        print(f"  신호 {len(sig) + 2 + len(new['wave'])}개 확인 · 바뀐 것 {n}개 · {got} ({datetime.now(T.KST):%H:%M} KST)")
        if got in ("sent", "none") and new != old:
            db.query(f"INSERT INTO user_state (k, v) VALUES ({lit(SEEN)}, {lit(json.dumps(new, ensure_ascii=False))}::jsonb) "
                     "ON CONFLICT (k) DO UPDATE SET v = EXCLUDED.v, updated_at = now();")
    except (DbError, T.TelegramError, ReadError, subprocess.TimeoutExpired) as e:
        print(f"[signal_alert] 실패: {type(e).__name__ if isinstance(e, subprocess.TimeoutExpired) else e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
