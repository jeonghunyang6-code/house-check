"""철도 소식 감지(collector/rail_news.py·jobs rail). 2026-12-26. 제목은 실제 기사에서 고른 것 + 앞으로 나올 꼴."""
from datetime import date

import pytest

from collector import rail_news as R
from collector.projects import PROJECTS
from jobs import policy_news as J

T0 = date(2026, 12, 26)


def art(press, title, pub=T0):
    return {"id": f"https://www.{press}.co.kr/a", "pub": pub, "title": title, "text": title}


def test_every_live_project_is_watched_once():
    names = [x.project for x in R.LINES if x.project]
    assert sorted(names) == sorted(p.name for p in PROJECTS if p.status not in ("개통", "취소"))   # 노선을 넣고 뺄 때 여기도 같이
    assert R.LINES[-1].key == R.PLAN and len({x.key for x in R.LINES}) == len(R.LINES)


@pytest.mark.parametrize("title, key, step", [
    ("위례신사선 신속예타 통과…18년 만에 본 궤도", "위례신사선", "승인·통과"),
    ("위례신사선 하남 연장·GTX-D·F, 5차 국가철도망 반영", "위례신사선 하남 연장", "계획 반영"),
    ("하남시, 위례신사선 연장·GTX-D·F 국가철도망 반영", "위례신사선 하남 연장", "계획 반영"),
    ("제5차 국가철도망 구축계획 확정·고시…GTX-D·E·F 담겼다", R.PLAN, "확정·고시"),
    ("강동하남남양주선 2·5공구 네 차례 유찰…수의계약·분리발주 검토", "9호선 5단계(강동하남남양주선)", "유찰"),
    ("강동하남남양주선 첫 삽…2031년 개통 목표", "9호선 5단계(강동하남남양주선)", "착공"),
    ("9호선 강동구간 28일 개통한다", "9호선 4단계", "개통"),
    ("송파하남선 착공…2032년 개통", "3호선 하남 연장(송파하남선)", "착공"),
    ("‘위례선 트램’ 12월 개통, 물 건너갔다", "위례선 트램", "늦어짐"),
    ("동북선 또 개통 연기…성북·노원 '한숨'", "동북선", "늦어짐"),
    ("서울시, 두산건설 서부선경전철 우선협상대상자 지위 취소…사업 다시...", "서부선", "취소·탈락"),
    ("7호선 청라 연장 개통 속도전…시험 운행 대상 조율", "7호선 청라 연장", None),
    ("인천시, GTX-D·E 등 5개 철도사업 국가계획 반영 '막판 총력'", "GTX-D", None),
    ("GTX-C 마침내 착공, 2031년 9월 개통 목표", "GTX-C", None),                     # 이미 착공한 노선
    ("“도시정비 사업 가속도…강북횡단선 임기 내 착공”", "강북횡단선", None),
    ("동북선 경전철 2027년 개통…상계~왕십리 환승 없이 25분", "동북선", None),       # 목표를 되풀이한 기사
    ("위례신사선 예타 통과 수혜 아파트 분양", "위례신사선", None),
])
def test_titles(title, key, step):
    x = R.line_of(title)
    assert (x.key, R.step_of(x, title)) == (key, step)


def test_candidates_need_three_presses_except_failed_bids():
    t = "송파하남선 착공…2032년 개통"
    two = [art("a", t), art("a", t + "."), art("b", t)]
    assert R.candidates(two, T0) == []
    assert R.candidates(two + [{**art("c", t), "id": "https://v.daum.net/v/1"}], T0) == []       # 포털은 안 셈
    assert R.candidates(two + [art("c", t, date(2026, 12, 20))], T0) == []                       # 사흘 밖
    assert [c.id for c in R.candidates(two + [art("c", t)], T0)] == ["3호선 하남 연장(송파하남선)|착공"]
    assert len(R.candidates([art(p, "송파하남선 1공구 또 유찰") for p in "ab"], T0)) == 1


def test_fresh_is_quiet_while_news_continues():
    c = R.candidates([art(p, "동북선 개통 연기") for p in "abc"], T0)
    new, seen = R.fresh(c, {}, T0)
    assert len(new) == 1 and seen == {"동북선|늦어짐": "2026-12-26"}
    assert R.fresh(c, seen, date(2027, 1, 9))[0] == [] and len(R.fresh(c, seen, date(2027, 1, 10))[0]) == 1


class FakeDb:
    def __init__(self): self.sql = []
    def query(self, q): self.sql.append(q)


@pytest.fixture
def job(monkeypatch):
    sent = []
    monkeypatch.setattr(J, "select", lambda db, q: [])
    monkeypatch.setattr(J, "fetch", lambda pages, queries: [{**art(p, t), "id": f"https://www.{p}.co.kr/{i}"} for p in "abc" for i, t in enumerate(("송파하남선 <착공>", "동북선 개통 연기"))])
    monkeypatch.setattr(J.T, "send_or_keep", lambda db, m: sent.append(m) or "sent")
    return sent


def test_job_sends_and_remembers(job, monkeypatch, capsys):
    monkeypatch.setattr(J.T, "enabled", lambda: True)
    db = FakeDb()
    J.rail(db, T0, 3, {"11710"})
    assert len(job) == 1 and "&lt;착공&gt;" in job[0] and job[0].index("송파하남선") < job[0].index("동북선")   # 관심 지역 먼저
    assert "⭐" in job[0] and "rail_news_seen" in db.sql[0]
    assert "⭐" not in capsys.readouterr().out                                                                  # 로그에는 관심 지역을 안 남김


def test_job_without_telegram_does_not_mark_seen(job, monkeypatch):
    monkeypatch.setattr(J.T, "enabled", lambda: False)
    db = FakeDb()
    J.rail(db, T0, 3)
    assert not job and not db.sql
