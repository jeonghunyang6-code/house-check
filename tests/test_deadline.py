"""정부 발표 연결(collector/press.py·official.match·jobs confirm)과 마감일 감시(collector/deadline.py·jobs due). 2026-12-24."""
import io
import json
import re
import urllib.error
from datetime import date

import pytest

from collector import deadline as D
from collector import official as O
from collector import press as PR
from collector.policy import UPCOMING
from jobs import policy_news as J

T0 = date(2026, 12, 24)


def art(press, title, text, pub=date(2026, 12, 28)):
    return {"id": f"https://www.{press}.co.kr/a", "pub": pub, "title": title, "text": f"{title} {text}"}


# ---- 마감일 감시 ----
def test_every_upcoming_has_one_watch():
    for d, k, t, _ in UPCOMING:
        assert sum(w.word in t for w in D.WATCH) == 1, t
    for w in D.WATCH:
        assert w.queries and all(re.compile(p) for p in (*w.must, *w.near, w.title))


def test_active_window():
    up = [(date(2026, 12, 31), "대출", "수도권 주담대 스트레스 금리 3% 유지 기한", "")]
    assert D.active(date(2026, 11, 30), up) == [] and len(D.active(date(2026, 12, 1), up)) == 1     # 31일 전 · 30일 전
    assert len(D.active(date(2027, 3, 1), up)) == 1 and D.active(date(2027, 3, 2), up) == []         # 60일 뒤 · 61일 뒤


def stress():
    return D.Due(date(2026, 12, 31), "대출", "수도권 주담대 스트레스 금리 3% 유지 기한", D.watch_of("스트레스 금리 3% 유지 기한"))


OK = "내년 상반기 수도권 주담대에는 스트레스 금리 3.0%가 유지된다."


def test_collect_counts_press_once_and_skips_others():
    x = D.collect(stress(), [
        art("a", "스트레스 DSR 유지", OK), art("a", "대출 규제 유지", OK), art("b", "주담대 심사 그대로", OK),
        art("c", "지방 스트레스 DSR 유예", "내년 상반기에도 지방 주담대에 2단계 스트레스 DSR이 유지된다."),          # 수도권 기준 아님
        art("d", "스트레스 DSR 전망", "내년 상반기 수도권 스트레스 금리 3%가 유지될 가능성이 크다."),                 # 전망
        art("e", "강남 전세 급등", OK),                                                                              # 제목이 다른 주제
        art("f", "스트레스 DSR 유지", OK, date(2026, 11, 1)),                                                        # 창 밖
        {**art("g", "스트레스 DSR 유지", OK), "id": "https://v.daum.net/v/1"}], T0)                                   # 포털
    assert len(x.press) == 2 and not x.found
    D.collect(x, [art("h", "스트레스 DSR 유지", OK)], T0)
    assert x.found


def test_stress_waits_for_final_notice():
    early = [art(p, "스트레스 DSR 유지", OK, date(2026, 12, 10)) for p in "abc"]                                       # 12-10 방침은 이미 확인함
    soon = [art(p, "내년 주담대 한도 어떻게", "내년 상반기 수도권에 적용할 스트레스 금리(현재 3.0%)는 이달 말 은행연합회가 고시한다.") for p in "def"]
    assert not D.collect(stress(), early + soon, date(2026, 12, 28)).press


def test_toh_trade_news_is_not_a_decision():
    w = D.watch_of("강남3구·용산 아파트 토허(서울시 지정)")
    assert not D.hit(w, "서울 토허 신청 26.8% 급감…강남 꺾여", "강남3구와 용산구의 토지거래허가 신청가격은 2.30% 떨어졌다. 서울시가 집계했다.")
    assert D.hit(w, "강남3구·용산 토허구역 재지정", "서울시는 도시계획위원회에서 강남3구·용산 토지거래허가구역을 재지정했다고 밝혔다.")


def test_note_once_each():
    x = stress()
    assert D.note(x, date(2026, 12, 20), []) is None                     # 아직 11일 남음
    assert D.note(x, T0, []) == "soon" and D.note(x, T0, ["soon"]) is None
    assert D.note(x, date(2026, 12, 31), ["soon"]) is None               # 그날까지는 유효
    assert D.note(x, date(2027, 1, 1), ["soon"]) == "past" and D.note(x, date(2027, 1, 2), ["soon", "past"]) is None
    x.press = {"a", "b", "c"}
    assert D.note(x, date(2027, 1, 5), ["soon", "past"]) == "found" and D.note(x, T0, ["found"]) is None
    s = D.Due(date(2027, 1, 1), "대출", "DSR 소득 산정 변경", D.watch_of("DSR 소득 산정 변경"))
    assert not s.past(date(2026, 12, 31)) and s.past(date(2027, 1, 1))   # 시행 예정은 그날부터


def test_calc_dues_only_calc_values():
    up = [(date(2026, 12, 31), "대출", "스트레스 금리 3% 유지 기한", ""), (date(2027, 1, 1), "대출", "DSR 소득 산정 변경 시행", ""),
          (date(2027, 6, 30), "토허", "서울 전역·경기 12곳 아파트 토허 연장분", "")]
    assert [(x[0], x[2]) for x in D.calc_dues(up)] == [("2026-12-31", "end"), ("2027-01-01", "start")]


class FakeDb:
    def __init__(self): self.state, self.sql = None, []
    def query(self, sql):
        self.sql.append(sql)
        if sql.lstrip().startswith("INSERT INTO user_state"):
            self.state = json.loads(re.search(r"'(\{.*\})'::jsonb", sql).group(1))
        return []


def run_due(monkeypatch, db, today, arts, sent, res="sent"):
    monkeypatch.setattr(J, "select", lambda d, q: [{"v": db.state}] if db.state else [])
    monkeypatch.setattr(J, "fetch", arts if callable(arts) else lambda *a: arts)
    monkeypatch.setattr(J.T, "enabled", lambda: True)
    monkeypatch.setattr(J.T, "send", lambda d, t: sent.append(t) or res)
    monkeypatch.setattr(J.DL, "active", lambda t: [stress()])
    J.due(db, today)


def test_due_sends_once_then_found(monkeypatch):
    db, sent = FakeDb(), []
    run_due(monkeypatch, db, T0, [], [], "quiet")
    assert db.state is None                                              # 조용한 시간이라 안 나갔으면 다음에 다시
    run_due(monkeypatch, db, T0, [], sent)
    run_due(monkeypatch, db, T0, [], sent)
    assert len(sent) == 1 and "D-7" in sent[0] and "못 찾음" in sent[0]
    arts = [art(p, "스트레스 DSR <유지>", OK) for p in "abc"]
    run_due(monkeypatch, db, date(2026, 12, 29), arts, sent)
    run_due(monkeypatch, db, date(2027, 1, 2), [], sent)                 # 찾은 뒤에는 다시 안 보냄
    assert len(sent) == 2 and "언론사 3곳" in sent[1] and "&lt;유지&gt;" in sent[1]


def test_due_blocked_search_is_not_missing(monkeypatch):
    def blocked(*a): raise J.NewsBlocked("HTTP 429")
    db, sent = FakeDb(), []
    run_due(monkeypatch, db, date(2027, 1, 1), blocked, sent)
    assert sent == [] and db.state is None


# ---- 정부 발표 연결 ----
XML = """<response><header><resultCode>0</resultCode></header><body>
<NewsItem><Title><![CDATA[서울 전역 토지거래허가구역 6개월 연장]]></Title><SubTitle1>아파트 대상</SubTitle1><DataContents><![CDATA[<p>본문&nbsp;글</p>]]></DataContents>
<ApproveDate>12/18/2026 11:00:00</ApproveDate><OriginalUrl>https://www.korea.kr/n?newsId=1</OriginalUrl><MinisterCode>국토교통부</MinisterCode></NewsItem></body></response>"""


def body(raw):
    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): return False
    return R(raw)


def test_press_parse_and_errors():
    (x,) = PR.parse(XML.encode())
    assert (x["d"], x["s"], x["b"], x["src"]) == ("2026-12-18", "아파트 대상", "본문 글", "국토교통부")
    with pytest.raises(PR.PressError, match="활용 신청"):
        PR.parse("<r><returnReasonCode>30</returnReasonCode></r>".encode())
    with pytest.raises(PR.PressError):
        PR.parse(b"not xml")


def test_press_fetch_retry_stop_and_mask(monkeypatch):
    monkeypatch.setenv("DATA_GO_KR_SERVICE_KEY", "SECRET+/=")
    calls = []
    def flaky(req, timeout=0):
        calls.append(req.full_url)
        if len(calls) == 1: raise TimeoutError()
        return body(XML.encode())
    assert len(PR.fetch(date(2026, 12, 15), date(2026, 12, 20), flaky, lambda s: None)) == 2 and len(calls) == 3   # 끊김 한 번 뒤 다시 + 두 구간
    calls.clear()
    def refused(req, timeout=0):
        calls.append(1)
        raise urllib.error.HTTPError(req.full_url, 403, "x", {}, io.BytesIO(b"bad key SECRET+/= SECRET%2B%2F%3D"))
    with pytest.raises(PR.PressError) as e:
        PR.fetch(date(2026, 12, 18), date(2026, 12, 18), refused, lambda s: None)
    assert len(calls) == 1 and "SECRET" not in str(e.value)              # 거절은 다시 안 부르고 키도 안 찍힘
    with pytest.raises(PR.PressError, match="0건"):                      # 칸 이름이 바뀌어 못 읽은 것을 '발표 없음'으로 읽지 않음
        PR.fetch(date(2026, 12, 18), date(2026, 12, 18), lambda r, timeout=0: body(b"<r><item/></r>"), lambda s: None)


def gov(t, s="", b="", d="2026-12-18"):
    return {"t": t, "s": s, "b": b, "d": d, "u": "https://www.korea.kr/1", "src": "국토교통부"}


def test_official_match_title_kind_and_skips_explainers():
    d = date(2026, 12, 18)
    assert O.match("토허", d, [gov("서울 전역 토지거래허가구역 6개월 연장")])
    assert O.match("대출", d, [gov("가계부채 관리 강화", "주담대 한도 6억 원으로 축소")])
    assert O.match("공급", d, [gov("수도권에 23만 호+α 추가 공급…부동산PF 자금지원 늘려 속도전", "공급 확대 방안")])
    assert not O.match("세금", d, [gov("공공이 기존 아파트 매입해 장기임대", "취득세 감면 확대")])          # 종류 말이 부제목에만
    assert not O.match("대출", d, [gov('금융위원장 "주담대 규제 유지"')])                                       # 발언 기사
    assert O.match("토허", d, [gov("주택시장 안정화 대책 발표", b="서울 전역을 토지거래허가구역으로 지정")])
    assert not O.match("토허", d, [gov("(설명자료) 토지거래허가구역 연장 보도 관련")])
    assert not O.match("토허", d, [gov("토지거래허가구역 통계 공개")])     # 결정 말 없음
    assert not O.match("세금", d, [gov("한국 재산세 비중 OECD 1위")])


def test_confirm_pg_and_message():
    msg = J.auto_msg([{"d": "2026-12-18", "kind": "토허", "n": 4, "title": "서울 토허 연장", "u": "https://www.korea.kr/1"}])
    assert "정부 발표와 맞음" in msg and "빼줘" in msg
    import os
    from pathlib import Path
    from collector.db import PsqlDb, select
    url = os.environ.get("HC_TEST_PG_URL")
    if not url:
        return
    db = PsqlDb(url)
    db.query("DROP TABLE IF EXISTS policy_news CASCADE;")
    for m in ("0067_policy_news.sql", "0082_policy_news_auto.sql"):
        db.query((Path(__file__).parent.parent / "db" / "migrations" / m).read_text(encoding="utf-8"))
    def put(kind, first, title, n=3):
        c = J.P.Cand(kind, first)
        c.press, c.titles = {f"p{i}" for i in range(n)}, [(first, title, "https://p1.kr/a"), (date(2026, 12, 19), title, "https://p2.kr/a")]
        return c
    d = date(2026, 12, 18)
    J.save(db, [put("토허", d, "서울 토허구역 연장"), put("세금", d, "재산세 비중 OECD 1위", 25), put("대출", d, "제2우주센터 남고흥으로")])
    items = [gov("서울 전역 토지거래허가구역 6개월 연장"), gov("주담대 한도 축소")]
    assert [r["kind"] for r in J.confirm(db, date(2026, 12, 19), items)] == ["토허"]     # 뉴스만(세금)·제목이 딴 얘기(대출)는 확인 전 그대로
    st = {r["kind"]: (r["status"], r["u"]) for r in select(db, "SELECT kind, status, official->>'u' u FROM policy_news")}
    assert st["토허"] == ("auto", "https://www.korea.kr/1") and st["세금"][0] == st["대출"][0] == "new"
    assert J.confirm(db, date(2026, 12, 19), items) == []


def test_press_failure_keeps_old_rule(monkeypatch):
    def bad(*a): raise PR.PressError("HTTP 403")
    monkeypatch.setattr(J.PR, "fetch", bad)
    assert J.press_items(T0) is None


def test_dsr_income_waits_for_final_rule():
    w = D.watch_of("DSR 소득 산정 변경")
    def due(): return D.Due(date(2027, 1, 25), "대출", "DSR 소득 산정 변경 시행 예정", w)
    ok = "금감원이 세칙을 확정해 DSR 소득 산정 기준이 1월 25일부터 시행된다."
    after, before = date(2027, 1, 12), date(2026, 12, 30)
    assert not D.collect(due(), [art(p, "DSR 소득 산정 시행", ok, before) for p in "abc"], after).press                    # 예고 때 기사
    assert not D.collect(due(), [art("a", "새해 달라지는 대출", "DSR 소득 산정은 1월부터 평균으로 바뀌어 시행된다.", after),
                                 art("b", "DSR 소득 산정 예고", "사전예고한 DSR 소득 산정 개정안을 1월 25일 시행한다.", after)], after).press
    assert D.collect(due(), [art(p, "DSR 소득 산정 시행", ok, after) for p in "abc"], after).found
