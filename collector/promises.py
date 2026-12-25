"""공급 약속 이행(2026-12-25 사용자 '이행 표시 시안' → '올리고 접어줘'). 처음 약속한 때와 지금 목표를 나란히 둔다. 손으로 관리한다.

- 발표만으로는 공급이 아니다(📖 공급 효과는 입주 때 나타난다 p.54~56) → 약속한 해와 실제 진행을 같이 본다.
- 출처는 정부 발표 또는 서로 다른 언론사 2곳 이상(collector/provenance.py, tests/test_provenance.py 가 배포 전에 막음).
- 첫 입주는 청약홈 공고(newtowns.presale_sql)가 있으면 화면이 그 값을 쓴다. 착공 실적은 KOSIS 국토부 월 통계(sources/kosis.py starts_sudo_all)라 저절로 바뀐다.
- 기한이 지났는데 끝났다고 안 적힌 단계는 화면에 '기한 지남', 금요일 주간 요약에 확인하라고 뜬다(overdue).
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Step:
    due: str       # YYYY-MM (끝난 것은 그 달, 앞으로는 목표의 마지막 달)
    show: str      # 화면에 적는 때('2027 상반기')
    label: str
    done: bool = False


@dataclass(frozen=True)
class Promise:
    name: str                       # 신도시·택지는 newtowns.py 이름과 같게(호수·입주 공고를 이름으로 붙인다)
    region_codes: tuple[str, ...]
    homes: str
    what: str                       # 약속한 것: '첫 입주' / '착공'
    first: str                      # 처음 약속한 때 YYYY 또는 YYYY-MM
    now: str                        # 지금 목표
    steps: tuple[Step, ...]
    sources: tuple[str, ...]
    checked: date


# 정부의 한 해 수도권 착공 목표(호)와 그해 정부 연말 전망. 실적은 KOSIS 전체 주택(다가구는 동 수, 국토부 보도자료와 같은 기준:
# 2026-01~10 합 110,011 = 국토부 10월 주택통계, 2026-12-25 대조)
STARTS_TARGET = {2026: (268_000, (218_000, 235_000),
                        ("https://www.newsis.com/view/NISX20261210_0003904047", "https://www.ajunews.com/view/20261210115914802"))}

_S1029 = ("https://www.korea.kr/news/policyNewsView.do?newsId=148974548", "https://www.newspim.com/news/view/20261126000803",
          "https://www.ajunews.com/view/20261029173452774",
          "https://www.sisajournal.com/news/articleView.html?idxno=392973", "http://www.weeklytoday.com/news/articleView.html?idxno=800957")   # 뒤는 주민공람 11-18 까지
_STEPS_1029 = (Step("2026-10", "2026.10", "발표", True), Step("2026-11", "2026.11", "주민 의견 듣기 끝", True),
               Step("2027-06", "2027 상반기", "지구 지정 목표"), Step("2030-12", "2030", "착공 목표"))

PROMISES: tuple[Promise, ...] = (
    # 처음 목표 2025: 2020-09 뉴시스·2022-06 아주경제·2026-07 이데일리. 중간에 2027-07 → 2029-06(오염토 정화). 공사 0%: 동아 2026-11-04, 국토부 설명 2025-12-01
    Promise("하남교산", ("41450",), "3.2~3.3만", "첫 입주", "2025", "2029-06",
            (Step("2018-12", "2018.12", "발표", True), Step("2024-10", "2024.10", "첫 단지 착공 신고(1,115가구)", True),
             Step("2026-11", "2026.11", "땅 정화 중, 공사 0%", True), Step("2029-06", "2029.06", "첫 입주 예정")),
            ("https://www.edaily.co.kr/news/newspath.asp?newsid=06520646645517472", "https://www.ajunews.com/view/20220617212359180",
             "https://www.donga.com/news/Economy/article/all/20261103/134960325/2", "https://www.newsis.com/view/NISX20261030_0003848907"), date(2026, 12, 25)),
    # 10·29 신규 택지. 지구 지정 목표는 기사마다 2027-02(뉴스핌)·상반기(아주) → 상반기
    Promise("하남미사 K-컬처", ("41450",), "1.2만", "착공", "2030", "2030", _STEPS_1029, _S1029, date(2026, 12, 25)),
    Promise("하남감일2", ("41450",), "0.65만", "착공", "2030", "2030", _STEPS_1029, _S1029, date(2026, 12, 25)),
    # 지구 지정 때(2025-12-01 국토부) 2030 착공 → 8·13 대책에서 2027 로 당김. 서울시 사전 협의가 5개월 멈췄다 11월 재개
    Promise("고덕역 도심복합", ("11740",), "2,486", "착공", "2027", "2027",
            (Step("2022-01", "2022.01", "후보지 발표", True), Step("2025-12", "2025.12", "지구 지정(이때는 2030 착공 계획)", True),
             Step("2026-11", "2026.11", "5개월 멈춘 서울시 협의 재개", True), Step("2027-12", "2027", "착공 목표(8·13 대책)")),
            ("https://www.korea.kr/news/policyNewsView.do?newsId=148955641", "https://www.newsis.com/view/NISX20260821_0003757306",
             "https://www.ajunews.com/view/20261118182220333", "https://www.newspim.com/news/view/20261008001162"), date(2026, 12, 25)),
)


def month_end(ym: str) -> date:
    y, m = int(ym[:4]), int(ym[5:7] or 12)
    return date(y, m, calendar.monthrange(y, m)[1])


def overdue(today: date) -> list[str]:
    """목표 달이 지났는데 끝났다고 안 적힌 단계(약속마다 첫 단계만)."""
    out = []
    for p in PROMISES:
        s = next((s for s in p.steps if not s.done), None)
        if s and month_end(s.due) < today:
            out.append(f"{p.name} {s.label}({s.show})")
    return out


def starts_year(pts: list[tuple[str, float]]) -> list | None:
    """[(YYYYMM, 호)] → [연도, 목표, 전망 아래, 전망 위, 마지막 달, 1월부터 합]. 목표가 있는 해 중 실적이 나온 가장 최근 해. 달이 비면 None(합이 틀리므로)."""
    d = {str(p): float(v) for p, v in pts}
    for y in sorted(STARTS_TARGET, reverse=True):
        ms = sorted(int(p[4:]) for p in d if p[:4] == str(y))
        if ms:
            if ms != list(range(1, ms[-1] + 1)):
                return None
            t, (lo, hi), _ = STARTS_TARGET[y]
            return [y, t, lo, hi, ms[-1], int(sum(d[f"{y}{m:02d}"] for m in ms))]
    return None


def export(pts: list[tuple[str, float]]) -> dict:
    from collector.complex_news import press_name
    return {"t": starts_year(pts),
            "p": [[p.name, list(p.region_codes), p.homes, p.what, p.first, p.now, [[s.due, s.show, s.label, int(s.done)] for s in p.steps],
                   [[press_name(u), u] for u in p.sources]] for p in PROMISES]}
