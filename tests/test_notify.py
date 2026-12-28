import io
import json
from datetime import datetime

from collector import telegram as T
from jobs import notify as N
from jobs.notify import eok, tag


class _Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False


class _Db:
    def __init__(self): self.sql = []
    def query(self, sql): self.sql.append(sql); return []


def test_tag_and_eok():
    assert eok(143000) == "14.3억" and eok(9500) == "9,500만"
    d = {"price_10k": 150000, "ref_10k": 140000, "prev_high_10k": 148000, "deal_type": "중개", "floor": 10}
    assert tag(d) == " (+7.1%) 🔺신고가"
    d = {"price_10k": 130000, "ref_10k": 140000, "prev_high_10k": 150000, "deal_type": "중개", "floor": 10}
    assert tag(d) == " (-7.1%) 🔻급매"
    assert "급매" not in tag({**d, "floor": 1}) and "급매" not in tag({**d, "deal_type": "직거래"})


def test_send_quiet_chat_and_split(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setattr(T, "select", lambda db, sql: [])
    calls = []

    def opener(req, timeout=0):
        m = req.full_url.rsplit("/", 1)[1]
        calls.append((m, req.data.decode()))
        if m == "getUpdates":
            return _Resp(json.dumps({"ok": True, "result": [{"message": {"chat": {"id": 42}}}]}).encode())
        return _Resp(b'{"ok": true}')
    db = _Db()
    assert T.send(db, "hi", opener, now=datetime(2026, 10, 21, 23, 0, tzinfo=T.KST)) == "quiet"
    assert T.send(db, "a" * 8000, opener, now=datetime(2026, 10, 21, 9, 30, tzinfo=T.KST)) == "sent"
    assert [c[0] for c in calls] == ["getUpdates", "sendMessage", "sendMessage", "sendMessage"]   # 3900자씩 나눔
    assert "chat_id=42" in calls[1][1] and "tg_chat" in db.sql[0]                                 # 대화 번호를 DB 에 저장
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN")
    assert T.send(db, "hi", opener) == "off"


def test_ask_reminder():
    from datetime import date
    from jobs.notify import ask_reminder
    info = {"a": {"name": "가", "ask_last": "2026-10-01"}, "b": {"name": "나", "ask_last": "2026-10-20"}, "c": {"name": "다", "ask_last": None}}
    out = ask_reminder(info, ["a", "b", "c"], date(2026, 10, 26))
    assert "가 10/01" in out[1] and "나" not in out[1] and "저장한 적 없음 1곳: 다" in out[2]
    assert ask_reminder({"b": info["b"]}, ["b"], date(2026, 10, 26)) == []


def test_restore_check_string_values():
    from jobs.user_state_restore import check
    # psql 은 jsonb 문자열 "84" 를 글자 84 로 준다 → 숫자로 바꿔 비교하면 '다름'이 됐던 것(2026-10-26 백업 시험)
    assert check({"v2-area": "84", "w": [1]}, {"v2-area": "84", "w": "[1]"}) == 0
    assert check({"w": [1]}, {"w": "[1]", "x": "1"}) == 1



def test_ipju_lines_groups_same_zone():
    from jobs.notify import ipju_lines
    rows = [{"s": "a", "name": "신혼희망타운", "h": 440, "ym": "202612"}, {"s": "b", "name": "신혼희망타운", "h": 440, "ym": "202612"},
            {"s": "c", "name": "다단지", "h": 900, "ym": "202701"}]
    class Db:
        def query(self, q): return rows
    out = ipju_lines(Db(), ["a", "b", "c", "d"], {"a": "가", "b": "나", "c": "다단지", "d": "라"})
    assert out == ["▪️ 가, 나: 신혼희망타운 440세대(12월)"]   # 자기 단지(다단지) 입주는 뺌, 입주 없는 라는 안 나옴


def test_daily_head_counts_quick_sales(monkeypatch):
    import jobs.notify as N
    rows = [{"apt_name": "가", "area_m2": 84, "floor": 10, "price_10k": 130000, "ref_10k": 140000, "prev_high_10k": None, "deal_type": "중개", "cd": "2026-10-27"},
            {"apt_name": "나", "area_m2": 84, "floor": 10, "price_10k": 141000, "ref_10k": 140000, "prev_high_10k": None, "deal_type": "중개", "cd": "2026-10-27"}]
    monkeypatch.setattr(N, "watch", lambda db: ["a"])
    monkeypatch.setattr(N, "deals", lambda db, seqs, days: rows)
    monkeypatch.setattr(N, "db_mb", lambda db: 100)
    monkeypatch.setattr(N, "redev_changes", lambda db, seqs: [])
    monkeypatch.setattr(N, "ops_lines", lambda db: ([], None))
    monkeypatch.setattr(N, "site", lambda db: "")
    monkeypatch.setattr(N, "my_area", lambda db: 84)
    monkeypatch.setattr(N, "apt_new", lambda db: ([], []))
    assert N.daily(None).split("\n")[0] == "🔔 <b>관심 단지 84㎡ 새 거래 2건</b> · 🔻<b>급매 1건</b>"
    monkeypatch.setattr(N, "deals", lambda db, seqs, days: rows[1:])
    assert N.daily(None).split("\n")[0] == "🔔 <b>관심 단지 84㎡ 새 거래 1건</b>"
    # 2026-11-12: 59㎡ 를 골랐으면 59㎡ 만 한 줄씩, 84㎡ 는 맨 아래 한 줄
    monkeypatch.setattr(N, "my_area", lambda db: 59)
    s59 = {**rows[0], "apt_name": "다", "area_m2": 59.06, "price_10k": 159500, "ref_10k": 162000}
    monkeypatch.setattr(N, "deals", lambda db, seqs, days: [s59, rows[1]])
    out = N.daily(None).split("\n")
    assert out[0] == "🔔 <b>관심 단지 59㎡ 새 거래 1건</b>" and out[1].startswith("🏠 다 59㎡") and out[2].startswith("↪️ 다른 평형: 나 84㎡ 14.1억")
    monkeypatch.setattr(N, "deals", lambda db, seqs, days: rows[1:])
    assert N.daily(None).split("\n")[:1] == ["🔔 <b>관심 단지 새 거래</b> (59㎡ 없음)"]


def test_my_area_follows_site_choice():
    """2026-11-11: 사이트에서 59㎡ 를 고르면 주간 요약도 59㎡(그 밖·없음은 84)."""
    from jobs.notify import my_area

    class _D:
        def __init__(self, v): self.v = v
        def query(self, sql): return [{"v": self.v}] if self.v is not None else []
    assert my_area(_D("59")) == 59 and my_area(_D(59)) == 59 and my_area(_D('"59"')) == 59
    assert my_area(_D(None)) == 84 and my_area(_D("73")) == 84 and my_area(_D("x")) == 84


def test_ask_one_counts_same_home_once():
    """같은 집을 중개사 여러 곳이 올리면 한 번만, 값·층·동이 다르면 따로."""
    from jobs.notify import ask_one
    a = {"t": "매매", "p": 100000, "ex": 59.9, "fl": "중", "dong": "101", "conf": "26.12.20"}
    rows = [a, {**a, "conf": "26.12.26"}, {**a, "p": 101000}, {**a, "dong": "102"}, {**a, "fl": "고"}, {**a, "t": "전세"}]
    assert len(ask_one(rows)) == 5


def test_ask_diff_same_rules_as_site():
    """사이트 호가 카드와 같은 규칙: 향은 안 보고 층은 저·중·고로, 같은 가격은 그대로."""
    from jobs.notify import ask_diff
    a = {"dong": "153", "tot": 19, "fl": "저", "ex": 59.02, "dir": "남향"}
    prev = [{**a, "p": 200000}, {**a, "p": 210000}, {"dong": "147", "tot": 14, "fl": "중", "ex": 59, "p": 230000}]
    now = [{**a, "fl": "3", "dir": "남서향", "p": 195000}, {**a, "p": 210000},                     # 3/19층 = 저, 향 달라도 같은 매물 → 내림 1
           {"dong": "147", "tot": 14, "fl": "중", "ex": 59.7, "p": 230000}, {"dong": "147", "tot": 14, "fl": "중", "ex": 59, "p": 210000}]
    assert ask_diff(prev, now) == {"dn": 1, "up": 0, "new": 1, "gone": 0}
    assert ask_diff(now, prev) == {"dn": 0, "up": 1, "new": 0, "gone": 1}


def test_flow_ask_due_only(monkeypatch):
    """흐름 칸 대장 단지 호가: 마지막 저장 13일+ 또는 저장 없음만, 모두 최근이면 안 보냄."""
    from datetime import date
    from collector.flow import GROUPS
    reps = [g[5][0] for g in GROUPS]
    rep = {g[0]: g[5][0] for g in GROUPS}   # 화면 순서가 바뀌어도 동네 이름으로
    apg, dc = rep["압구정"], rep["대치"]
    nv = {s: {"2026-12-10": []} for s in reps}
    nv[apg] = {"2026-11-20": [], "2026-11-29": []}   # 압구정 14일 전
    del nv[dc]                                         # 대치 저장 없음

    sent = {"v": None}

    def sel(db, sql):
        if "flowask_sent" in sql:
            return [sent] if sent["v"] else []
        if "v2-naver" in sql:
            return [{"v": json.dumps(nv)}]
        if "v2-ask" in sql:
            return []
        if "site_url" in sql:
            return [{"v": "https://x"}]
        return [{"s": apg, "n": "현대1차(12,13동)"}, {"s": dc, "n": "은마"}]
    monkeypatch.setattr(N, "select", sel)
    monkeypatch.setattr(N, "SITE", "")
    t = N.flow_ask(None, date(2026, 12, 13))
    assert "2/14곳" in t and "대치 은마 · 처음" in t and "압구정 현대1차 · 11/29 저장" in t and "https://x" in t
    nv[apg] = {"2026-12-02": []}; nv[dc] = {"2026-12-12": []}   # 11일 전·1일 전 → 안 보냄(기준 12일)
    assert N.flow_ask(None, date(2026, 12, 13)) is None
    del nv[dc]; sent["v"] = "2026-12-12"                # 토요일에 보냈으면 일요일엔 다시 안 보냄, 일주일 뒤엔 다시
    assert N.flow_ask(None, date(2026, 12, 13)) is None
    assert "대치 은마 · 처음" in N.flow_ask(None, date(2026, 12, 19))
    auto = {"s": {x: {"2026-12-18": [[84, 84, 1, 1, 1]]} for x in reps}}   # 자동으로 받은 곳은 저장하라고 안 함(2026-12-23)
    monkeypatch.setattr(N, "_auto_asks", lambda db: auto)
    assert N.flow_ask(None, date(2026, 12, 19)) is None


def _apt(**k):
    r = {"h": "1", "nm": "가", "ad": "경기도 용인시 처인구 이동읍", "ty": "민영", "ss": "2026-12-14", "se": "2026-12-15", "rs": "2026-12-16", "re": "2026-12-16",
         "w": "2026-12-23", "u": "https://www.applyhome.co.kr/ai/x?houseManageNo=1", "p59": 43900, "p84": None, "lf": 98, "cs": "2026-12-14", "ce": "2026-12-16", "ok": True}
    r.update(k)
    return r


def test_apt_lines_order_price_schedule():
    """2026-12-11 사용자: 새 청약 공고 텔레그램. ⭐(관심 단지 시군구) → 생애최초 있는 곳 순. 링크는 청약홈만."""
    from datetime import date
    rows = [_apt(h="1", nm="용인<A>", lf=0),
            _apt(h="2", nm="하남", ad="경기도 하남시 천현동", ss=None, se=None, cs="2026-12-15", ce="2026-12-18", rs="2026-12-15", re="2026-12-18",
                 u="javascript:alert(1)", p59=None, p84=88000, lf=None),
            _apt(h="3", nm="의왕", ad="경기도 의왕시 삼동", lf=5)]
    out = N.apt_lines(rows, ["41450-123"], 59, date(2026, 12, 11))
    assert out[0] == "🏢 <b>새 청약 공고 3건</b> · ⭐관심 지역 1건"
    assert out[1] == "" and out[5] == "" and out[9] == ""                     # 2026-12-12: 공고마다 빈 줄(폰에서 빽빽함)
    assert out[2] == "⭐ 하남 · 하남시 · 민영"                                  # 관심 지역 먼저, 청약홈 아닌 주소는 링크 없음
    assert out[3] == "   84형 8.8억" and out[4] == "   접수 12.15~18 · 1순위 12.15 · 발표 12.23 · D-4"   # 59형 없으면 다른 평형
    assert out[6].startswith('▪️ <a href="https://www.applyhome.co.kr/') and ">의왕</a>" in out[6]   # 생애최초 있는 곳이 다음
    assert out[7] == "   59형 <b>4.39억</b> · 생애최초 특공 <b>5세대</b>"
    assert out[8] == "   특공 12.14~15 · 1순위 12.16 · 발표 12.23 · D-3"
    assert "용인&lt;A&gt;" in out[10] and "용인시 처인구" in out[10] and out[11].endswith("생애최초 특공 없음")
    assert out[-2] == ""
    assert out[-1] == "자격·가점은 공고문에서 확인"
    assert N.apt_lines([], ["41450-1"], 59, date(2026, 12, 11)) == []
    # 2026-12-12: 사이트에서 직접 고른 관심 지역이 있으면 그것(시 전체 '경기 용인시' = 처인구 포함), 관심 단지 지역은 안 씀
    own = N.apt_lines(rows, ["41450-123"], 59, date(2026, 12, 11), ["경기 용인시"])
    assert own[0] == "🏢 <b>새 청약 공고 3건</b> · ⭐관심 지역 1건" and own[2].startswith("⭐ ") and "용인" in own[2]
    # 시·도까지 맞아야: '인천 중구'를 골랐으면 서울 중구 공고는 아님
    seoul = [_apt(ad="서울특별시 중구 신당동")]
    assert "⭐" not in N.apt_lines(seoul, [], 59, date(2026, 12, 11), ["인천 중구"])[0]
    assert "⭐" in N.apt_lines(seoul, [], 59, date(2026, 12, 11), ["서울 중구"])[0]
    many = N.apt_lines([_apt(h=str(i)) for i in range(10)], [], 84, date(2026, 12, 11))
    assert many[0] == "🏢 <b>새 청약 공고 10건</b>" and "… 외 2건(사이트 계획 탭)" in many


def test_daily_apt_only_and_mark_after_send(monkeypatch):
    """새 공고만 있어도 보냄. '알림 끝'은 보낸 뒤에만(조용한 시간이면 다음 날 다시)."""
    for k, v in {"watch": lambda db: [], "deals": lambda db, s, d: [], "db_mb": lambda db: 100, "redev_changes": lambda db, s: [],
                 "ops_lines": lambda db: ([], None), "site": lambda db: "", "my_area": lambda db: 59,
                 "apt_new": lambda db: ([_apt()], ["1", "9"]), "connect": lambda b: _Db(), "mark_redev": lambda db: None,
                 "apt_regions": lambda db: []}.items():
        monkeypatch.setattr(N, k, v)
    marked = []
    monkeypatch.setattr(N, "mark_apt", lambda db, hs: marked.append(list(hs)))
    assert N.daily(None).startswith("🏢 <b>새 청약 공고 1건</b>")
    monkeypatch.setattr(N.T, "send", lambda db, text, force=False: "quiet")
    assert N.main(["daily"]) == 0 and marked == []
    monkeypatch.setattr(N.T, "send", lambda db, text, force=False: "sent")
    assert N.main(["daily"]) == 0 and marked == [["1", "9"]]
    monkeypatch.setattr(N, "apt_new", lambda db: ([], ["9"]))   # 알릴 게 없으면 넘긴 것(임대·끝난 공고)만 '알림 끝'
    assert N.main(["daily"]) == 0 and marked[-1] == ["9"]

    # mode apt: 청약만 보내고, 보낸 뒤에만 '알림 끝'
    monkeypatch.setattr(N, "apt_new", lambda db: ([_apt()], ["1"]))
    sent = []
    monkeypatch.setattr(N.T, "send", lambda db, text, force=False: sent.append(text) or "sent")
    assert N.main(["apt"]) == 0 and sent[-1].startswith("🏢 <b>새 청약 공고 1건</b>") and "관심 단지" not in sent[-1] and marked[-1] == ["1"]


def test_safe_html_and_line_chunks():
    """2026-12-11 금요일 주간 요약이 HTTP 400: 역전세 줄의 '지금 4억 < 2년 전' 이 태그로 읽힘."""
    assert T.safe("🚨 지금 4억 < 2년 전 · <b>굵게</b> R&D &amp; <a href=\"https://x\">링크</a>") == \
        "🚨 지금 4억 &lt; 2년 전 · <b>굵게</b> R&amp;D &amp; <a href=\"https://x\">링크</a>"
    lines = ["<b>" + "가" * 30 + "</b>"] * 300
    cs = T.chunks("\n".join(lines))
    assert len(cs) > 1 and all(len(c) <= 3900 and c.count("<b>") == c.count("</b>") for c in cs)
    assert "\n".join(cs) == "\n".join(lines)
    assert T.chunks("a" * 8000) == ["a" * 3900, "a" * 3900, "a" * 200]


def test_weekly_jeonse_line_has_no_raw_lt():
    import re
    src = open(N.__file__, encoding="utf-8").read()
    assert not re.search(r'sig\.append\(f"[^"]* < ', src)


def test_apt_regions_reads_site_plan(monkeypatch):
    monkeypatch.setattr(N, "select", lambda db, sql: [{"v": {"save": 250, "rg": ["경기 하남시", 3, ""]}}])
    assert N.apt_regions(None) == ["경기 하남시"]
    monkeypatch.setattr(N, "select", lambda db, sql: [{"v": json.dumps({"save": 250})}])
    assert N.apt_regions(None) == []
    monkeypatch.setattr(N, "select", lambda db, sql: [])
    assert N.apt_regions(None) == []


def test_quiet_carry_over(monkeypatch):
    """조용한 시간에 막힌 매일 알림은 그날부터 다시 모으고, 주간 요약은 금~일 중 이번 주 안 보냈으면(2026-12-16)."""
    from datetime import date
    st = {}
    monkeypatch.setattr(N, "select", lambda db, sql: [{"v": st[k]} for k in st if f"'{k}'" in sql])

    class Db:
        def query(self, sql):
            for k in (N.DAILY_PENDING, N.WEEKLY_SENT):
                if f"'{k}'" in sql:
                    if sql.startswith("DELETE"):
                        st.pop(k, None)
                    elif "DO NOTHING" not in sql or k not in st:
                        st[k] = sql.split("to_jsonb('")[1][:10]
            return []
    db = Db()
    d16, d18 = date(2026, 12, 16), date(2026, 12, 18)
    assert N.daily_days(db, d16) == 1
    N._set_date(db, N.DAILY_PENDING, d16, keep=True)
    N._set_date(db, N.DAILY_PENDING, date(2026, 12, 17), keep=True)   # 첫 막힌 날 유지
    assert st[N.DAILY_PENDING] == "2026-12-16" and N.daily_days(db, d18) == 3 and N.daily_days(db, date(2027, 1, 30)) == 7
    # 주간: 목요일 아님, 금·토 아직 안 보냈으면 보냄, 금요일에 보냈으면 토·일엔 안 보냄, 다음 주 금요일엔 다시
    assert not N.weekly_due(db, date(2026, 12, 17))
    assert N.weekly_due(db, d18) and N.weekly_due(db, date(2026, 12, 19))
    N._set_date(db, N.WEEKLY_SENT, d18)
    assert not N.weekly_due(db, date(2026, 12, 19)) and not N.weekly_due(db, date(2026, 12, 20)) and N.weekly_due(db, date(2026, 12, 25))
    # main: 막히면 남기고, 보내면 지움 — 막힌 날부터 기간이 넓어짐
    st.clear()
    days = []
    for k, v in {"daily": lambda d, o, a, n: days.append(n) or "x", "connect": lambda b: db}.items():
        monkeypatch.setattr(N, k, v)
    monkeypatch.setattr(N.T, "send", lambda d, t, force=False: "quiet")
    assert N.main(["daily"]) == 0 and N.DAILY_PENDING in st
    monkeypatch.setattr(N.T, "send", lambda d, t, force=False: "sent")
    assert N.main(["daily"]) == 0 and N.DAILY_PENDING not in st and days == [1, 1]


def test_send_or_keep_then_flush(monkeypatch):
    """새벽에 못 보낸 알림은 남겼다가 낮에 한 번만(2026-12-25)."""
    st, sent = {}, []

    class Db:
        def query(self, sql):
            if sql.startswith("DELETE"):
                st.pop("v", None)
            elif sql.startswith("INSERT"):
                st["v"] = json.loads(sql.split("VALUES (", 1)[1].split(", ", 1)[1].split("::jsonb", 1)[0].strip("'").replace("''", "'"))
            return []
    db = Db()
    at = lambda d, h: datetime(2026, 12, d, h, 0, tzinfo=T.KST)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setattr(T, "select", lambda d, sql: [{"v": st["v"]}] if "v" in st else [])
    monkeypatch.setattr(T, "chat_id", lambda d, o=None: "1")
    monkeypatch.setattr(T, "_call", lambda m, p, o=None: sent.append(p["text"]))
    assert T.send_or_keep(db, "틀리면 '빼줘'", at(24, 2)) == "kept(quiet)" and T.send_or_keep(db, "둘", at(24, 3)) == "kept(quiet)"
    assert T.flush(db, at(24, 5)) == 0 and sent == []                      # 아직 새벽
    assert T.flush(db, at(24, 9)) == 2 and sent == ["틀리면 '빼줘'", "둘"]  # 글마다 따로, 순서대로
    assert T.flush(db, at(24, 10)) == 0 and "v" not in st                  # 두 번 안 감
    assert T.send_or_keep(db, "낮", at(24, 12)) == "sent" and "v" not in st

    def fail(m, p, o=None):
        if p["text"] == "b":
            raise T.TelegramError("HTTP 500")
        sent.append(p["text"])
    monkeypatch.setattr(T, "_call", fail)
    T.send_or_keep(db, "a", at(25, 1)); assert T.send_or_keep(db, "b", at(25, 12)) == "kept(실패 TelegramError)"
    assert T.flush(db, at(25, 13)) == 1 and [r["t"] for r in st["v"]] == ["b"]   # 실패한 것만 남음
    assert T.flush(db, datetime(2027, 1, 5, 9, 0, tzinfo=T.KST)) == 0 and "v" not in st   # 7일 넘게 묵으면 버림
