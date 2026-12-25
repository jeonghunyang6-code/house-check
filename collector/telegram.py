"""텔레그램 알림 보내기. 봇 토큰은 환경 변수 TELEGRAM_BOT_TOKEN(출력 금지).

대화 번호(chat id)는 TELEGRAM_CHAT_ID 가 있으면 그것, 없으면 DB user_state 'tg_chat', 그것도 없으면 봇이 받은 메시지(getUpdates — 2026-10-27 부터 웹훅(web/api/tg.js)을 걸어 두므로 getUpdates 는 409 로 실패, tg_chat 이 이미 있어 쓰이지 않음)에서
가장 최근 보낸 사람으로 정해 DB 에 저장한다 → 사용자는 봇에게 아무 말이나 한 번 보내 두면 된다.
조용한 시간(22~07시 KST)에는 보내지 않는다(알림은 그 시간에 돌지 않게 짰지만 늦게 돈 경우 대비).
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from collector.db import Db, lit, select

API = "https://api.telegram.org/bot{token}/{method}"
KST = ZoneInfo("Asia/Seoul")
QUIET = (22, 7)


class TelegramError(RuntimeError):
    pass


def _call(method: str, params: dict, opener=urllib.request.urlopen) -> dict:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise TelegramError("TELEGRAM_BOT_TOKEN 없음")
    req = urllib.request.Request(API.format(token=token, method=method), data=urllib.parse.urlencode(params).encode())
    try:
        with opener(req, timeout=30) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:   # 토큰이 들어간 주소는 찍지 않는다
        raise TelegramError(f"HTTP {e.code} {method}") from None
    if not d.get("ok"):
        raise TelegramError(f"{method}: {d.get('description', '')[:100]}")
    return d


def enabled() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN"))


def quiet(now: datetime | None = None) -> bool:
    h = (now or datetime.now(KST)).hour
    return h >= QUIET[0] or h < QUIET[1]


def chat_id(db: Db, opener=urllib.request.urlopen) -> str | None:
    if os.environ.get("TELEGRAM_CHAT_ID"):
        return os.environ["TELEGRAM_CHAT_ID"]
    got = select(db, "SELECT v FROM user_state WHERE k = 'tg_chat'")
    if got:
        v = got[0]["v"]
        return str(json.loads(v) if isinstance(v, str) else v)
    ups = _call("getUpdates", {"limit": 20}, opener).get("result", [])
    chats = [u[k]["chat"]["id"] for u in ups for k in ("message", "edited_message", "my_chat_member") if k in u and "chat" in u[k]]
    if not chats:
        return None
    cid = str(chats[-1])
    db.query(f"INSERT INTO user_state (k, v) VALUES ('tg_chat', {lit(json.dumps(cid))}::jsonb) ON CONFLICT (k) DO UPDATE SET v = EXCLUDED.v, updated_at = now();")
    return cid


_TAG = re.compile(r"<(?!/?(?:b|i|u|s|a|code|pre)\b)")
_AMP = re.compile(r"&(?!(?:amp|lt|gt|quot|#\d+);)")


def safe(text: str) -> str:
    """parse_mode HTML 이 받는 꼴로: 태그가 아닌 '<'·'&' 는 글자로. 하나만 섞여도 메시지 전체가 400 으로 안 감(2026-12-11 주간 요약 '지금 4억 < 2년 전')."""
    return _TAG.sub("&lt;", _AMP.sub("&amp;", text))


def chunks(text: str, n: int = 3900) -> list[str]:
    """한 메시지 4096자 제한. 줄 경계에서 자름(태그 중간에서 잘리면 400)."""
    out = []
    while len(text) > n:
        cut = text.rfind("\n", 0, n)
        cut = cut if cut > 0 else n
        out.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return out + ([text] if text else [])


def send(db: Db, text: str, opener=urllib.request.urlopen, now: datetime | None = None, force: bool = False) -> str:
    """보냈으면 'sent', 아니면 이유('off'·'quiet'·'no_chat'). force = 사람이 직접 누른 시험은 조용한 시간에도."""
    if not enabled():
        return "off"
    if quiet(now) and not force:
        return "quiet"
    cid = chat_id(db, opener)
    if not cid:
        return "no_chat"
    for c in chunks(safe(text)):
        _call("sendMessage", {"chat_id": cid, "text": c, "parse_mode": "HTML", "disable_web_page_preview": "true"}, opener)
    return "sent"


WAIT = "tg_wait"     # user_state: 못 보낸 글 [{"at": 날짜, "t": 글}]
WAIT_DAYS = 7        # 이보다 오래 묵은 글은 버림


def _waiting(db: Db) -> list[dict]:
    got = select(db, f"SELECT v FROM user_state WHERE k = {lit(WAIT)}")
    v = (json.loads(got[0]["v"]) if isinstance(got[0]["v"], str) else got[0]["v"]) if got else []
    return v if isinstance(v, list) else []


def _keep(db: Db, rows: list[dict]) -> None:
    if not rows:
        db.query(f"DELETE FROM user_state WHERE k = {lit(WAIT)};")
        return
    db.query(f"INSERT INTO user_state (k, v) VALUES ({lit(WAIT)}, {lit(json.dumps(rows, ensure_ascii=False))}::jsonb) "
             "ON CONFLICT (k) DO UPDATE SET v = EXCLUDED.v, updated_at = now();")


def send_or_keep(db: Db, text: str, now: datetime | None = None) -> str:
    """한 번만 만들어지는 알림용(2026-12-25): 조용한 시간·전송 실패면 글을 남겨 두고 'kept' → flush() 가 다음에 보낸다.
    정책 확인 예약이 몇 시간씩 밀려 새벽에 돌면서, 새 후보가 '이미 알림'으로 적히고 텔레그램은 안 가던 것."""
    try:
        got = send(db, text, now=now)
    except (TelegramError, OSError) as e:
        got = f"실패 {type(e).__name__}"
    if got in ("sent", "off"):
        return got
    _keep(db, [*_waiting(db), {"at": (now or datetime.now(KST)).date().isoformat(), "t": text}])
    return f"kept({got})"


def flush(db: Db, now: datetime | None = None) -> int:
    """남겨 둔 글을 하나씩 보냄(글마다 따로 — '빼줘' 답장이 그 글만 읽게). 보낸 수."""
    if not enabled() or quiet(now):
        return 0
    rows = _waiting(db)
    today, n = (now or datetime.now(KST)).date(), 0
    live = [r for r in rows if (today - datetime.fromisoformat(r["at"]).date()).days <= WAIT_DAYS]
    if len(live) < len(rows):
        _keep(db, live)
    while live:
        try:
            if send(db, live[0]["t"], now=now) != "sent":
                break
        except (TelegramError, OSError):
            break
        live = live[1:]
        _keep(db, live)   # 보낼 때마다 지움: 중간에 멈춰도 두 번 가지 않게
        n += 1
    return n
