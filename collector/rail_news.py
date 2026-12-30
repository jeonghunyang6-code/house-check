"""철도 소식 감지: 뉴스 제목에서 '○○선 착공·개통 연기·예타 통과' 같은 단계 변화를 찾아 후보로(2026-12-26 사용자 '철도 알림 만들기').

collector/projects.py 의 단계·개통 목표는 손으로 관리 → 이 후보가 텔레그램으로 오면 기사를 확인하고 projects.py 를 고친다(자동으로 바꾸지 않음).
판정은 기사 제목만(요약문은 노선을 스치듯 말하는 지역·분양 기사가 많음): 노선 이름 + 단계 말, 요구·전망·홍보 말 없음.
후보 = 같은 노선·같은 소식을 서로 다른 언론사 🔧3곳 이상(유찰·역 위치는 2곳). 이미 지난 단계(착공한 노선의 '착공')는 뺀다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from collector.policy_news import DENY, press_of
from collector.projects import PROJECTS
from collector.provenance import NOT_PRESS

MIN_PRESS = 3   # 🔧 서로 다른 언론사 수(정책 감지와 같게)
# 🔧 공사 입찰은 건설 매체 위주로만 나옴(2026-09 송파하남선 1공구 유찰 2곳). 역 위치는 제목이 매체마다 달라 3곳을 못 채움
# (2026-12-30 실제 제목 6,677개에서 걸린 것 3개, 잘못 알렸을 것 0)
MIN_BY = {"유찰": 2, "역 위치": 2}
QUIET = 14      # 🔧 같은 노선·같은 소식은 마지막으로 본 날부터 이 날수가 지나야 다시 알림(기사가 이어지는 동안은 조용히)


@dataclass(frozen=True)
class Line:
    key: str                     # 알림에 쓰는 이름
    pat: str                     # 제목에서 찾을 말
    query: str
    project: str = ""            # projects.PROJECTS 이름(없으면 아직 목록에 없는 노선)
    codes: tuple[str, ...] = ()  # project 가 없을 때 지나는 시군구
    skip: str = ""               # 이 말이 있으면 다른 노선 이야기


# 구체적인 노선을 앞에: 한 제목은 처음 맞는 노선 하나로만 센다(GTX-A 삼성역·창릉역, 위례신사선 본선·하남 연장)
LINES: tuple[Line, ...] = (
    Line("위례신사선 하남 연장", r"위례신사선.{0,6}(?:하남|감일)|하남시?.{0,6}위례신사선.{0,3}연장|위신선.{0,6}(?:하남|감일)", "위례신사선 하남 연장", codes=("41450",)),
    Line("위례신사선", r"위례\s?신사선|위신선", "위례신사선", "위례신사선"),
    Line("위례과천선", r"위례\s?[~∼·-]?\s?과천선|위과선", "위례과천선", "위례과천선(정부과천청사~압구정·법조타운)"),
    Line("위례선 트램", r"위례선|위례\s?(?:신도시\s?)?트램", "위례선 트램", "위례선 트램(마천~복정·남위례)"),
    Line("9호선 4단계", r"9호선\s?4단계|9호선.{0,10}(?:고덕|강일|강동)(?!\s?하남)", "9호선 4단계 연장", "9호선 4단계(중앙보훈병원~고덕강일)"),
    Line("9호선 5단계(강동하남남양주선)", r"강동\s?[~∼·-]?\s?하남\s?[~∼·-]?\s?남양주|9호선\s?[56]단계|9호선.{0,8}(?:하남|미사|남양주|왕숙)", "강동하남남양주선",
         "9호선 5단계(강동하남남양주선, 고덕강일~미사~진접2)"),
    Line("3호선 하남 연장(송파하남선)", r"송파\s?[~∼·-]?\s?하남선|3호선.{0,8}(?:하남|교산|감일)", "송파하남선", "3호선 연장(송파하남선, 오금~하남시청)"),
    Line("GTX-A 삼성역", r"(?:GTX|지티엑스).{0,12}삼성역|삼성역.{0,14}GTX", "GTX-A 삼성역", "GTX-A 서울역~수서(삼성역)"),
    Line("GTX-A 창릉역", r"창릉역", "GTX 창릉역", "GTX-A 창릉역"),
    Line("GTX-B", r"GTX\s?[-–]?\s?B", "GTX-B 착공", "GTX-B 인천대입구~마석"),
    Line("GTX-C", r"GTX\s?[-–]?\s?C", "GTX-C 착공", "GTX-C 덕정~수원"),
    Line("GTX-D", r"GTX\s?[-–]?\s?D", "GTX-D", codes=("11740", "41450")),
    Line("신안산선", r"신안산선", "신안산선 개통", "신안산선 안산·시흥~여의도"),
    Line("동북선", r"동북선", "동북선 경전철", "동북선 왕십리~상계"),
    Line("7호선 청라 연장", r"7호선.{0,8}청라|청라.{0,10}7호선", "7호선 청라 연장", "7호선 청라 연장"),
    Line("월곶판교선", r"월곶\s?[~∼·-]?\s?판교|월판선|경강선.{0,6}월곶", "월곶판교선", "월곶판교선(월곶~판교)"),
    Line("인덕원동탄선", r"인덕원\s?[~∼·-]?\s?(?:수원\s?)?동탄|동인선|인동선", "인덕원동탄선", "인덕원동탄선(인덕원~동탄)"),
    Line("신분당선 서북부 연장", r"신분당선.{0,8}(?:서북부|은평|삼송|고양)", "신분당선 서북부 연장", "신분당선 서북부 연장(용산~삼송)"),
    Line("신분당선 호매실 연장", r"신분당선.{0,10}(?:호매실|봉담|수원|광교)", "신분당선 호매실", "신분당선 연장(광교~호매실)"),
    Line("대장홍대선", r"대장\s?[~∼·-]?\s?홍대", "대장홍대선", "대장홍대선(부천 대장~홍대입구)"),
    Line("7호선 옥정~포천", r"옥정\s?[~∼·-]?\s?포천|7호선.{0,8}포천", "옥정포천선", "7호선 연장(옥정~포천)"),
    Line("7호선 도봉산~옥정", r"도봉산\s?[~∼·-]?\s?옥정|7호선.{0,8}(?:옥정|양주)", "7호선 옥정 연장", "7호선 연장(도봉산~옥정)"),
    Line("우이신설선 방학 연장", r"우이\s?[~∼·-]?\s?(?:신설선.{0,6}(?:연장|방학)|방학)", "우이신설선 연장", "우이신설선 연장(솔밭공원~방학)"),
    Line("서해선 서화성~원시", r"서해선.{0,12}(?:서화성|원시|미개통|단절)|서화성\s?[~∼·-]?\s?원시", "서해선 서화성 원시", "서해선 서화성~원시"),
    Line("인천발 KTX", r"인천발\s?KTX", "인천발 KTX", "인천발 KTX(송도·초지·어천)"),
    Line("수원발 KTX", r"수원발\s?KTX", "수원발 KTX", "수원발 KTX(수원역)"),
    Line("여주~원주", r"여주\s?[~∼·-]?\s?원주", "여주원주 복선전철", "경강선 여주~원주"),
    Line("수서광주선", r"수서\s?[~∼·-]?\s?(?:경기\s?)?광주(?:선|\s?복선)", "수서광주선", "수서광주선(수서~모란~경기광주)"),
    Line("서부선", r"(?<![가-힣])서부선", "서부선 경전철", "서부선 새절~서울대입구", skip=r"경남|김해|창원|서부경남|대구"),
    Line("강북횡단선", r"강북횡단선", "강북횡단선", "강북횡단선 목동~청량리"),
    Line("제5차 국가철도망", r"국가\s?철도망", "국가철도망 구축계획"),
)

STEPS: tuple[tuple[str, str], ...] = (   # 앞에 있는 것이 이긴다(제목 하나에 소식 하나)
    ("취소·탈락", r"(?:지위|지정|사업|협약|면허).{0,4}(?:취소|해지|철회|박탈)|백지화|(?:예타|예비타당성|민투심|적격성).{0,8}(?:탈락|불발|부결|미통과)"),
    ("유찰", r"유찰(?!\s?(?:되면|시|땐|하면))"),
    ("사업자 모집", r"(?:사업자|민자|민간투자|민간사업자).{0,8}(?:재공고|재공모|모집|공모)|재공고"),
    ("공사 중단·사고", r"공사\s?(?:전면\s?)?(?:중단|중지)|작업\s?중지|붕괴|땅\s?꺼짐|싱크홀"),
    ("늦어짐", r"(?:개통|착공|준공|완공|사업|공사|정차).{0,20}(?:연기|지연|늦어|늦춰|미뤄|미뤘|밀려|밀렸|차질|순연|무산|불발|물\s?건너|불가|해\s?넘|(?:내년|내후년|\d{4}년)(?:으)?로)|(?:연기|지연|늦어진|미뤄진).{0,6}(?:개통|착공|준공)"),
    ("공사 재개", r"(?:공사|굴착|작업).{0,4}재개"),
    ("착공", r"착공(?!\s?(?:전|안|못|시기|목표|지연|연기))|첫\s?삽|기공식"),
    # 'NNNN년 개통'은 목표를 되풀이한 기사라 날짜·시작이 정해진 말이 있을 때만
    ("개통", r"개통(?:했|식|일\s?확정)|(?:\d+일|오늘|내일|드디어|마침내).{0,14}개통|개통(?!\s?일정).{0,8}(?:\d+일|확정)|\d+월(?:부터)?.{0,20}(?:개통한다|운행\s?(?:시작|개시))|영업\s?시운전"),
    ("승인·통과", r"(?:예타|예비타당성|적격성|민투심|기본계획|실시계획|사업계획|실시협약|도시철도망|우선협상).{0,14}(?:통과|승인|고시|체결|의결|확정|선정|면제|지정)|(?:통과|승인).{0,4}(?:예타|예비타당성)"),
    ("계획 반영", r"(?:철도망|광역교통|시행계획|구축계획).{0,18}(?:반영|포함|담겼|담겨)|(?:반영|포함).{0,10}(?:철도망|광역교통)"),
    # 2026-12-30 사용자 '알림만 보강': 계획만 있는 노선은 화면에 안 넣는 대신, 단지마다 유불리가 갈리는 역 위치·정차·경유 결정(빠진 것도)을 알린다
    ("역 위치", r"(?:역명|역\s?이름|역\s?위치|역사\s?위치|정거장|출입구).{0,8}(?<!미)(?:확정|결정|추가|신설|변경|제외)"
                r"|(?:(?<!무)정차역|추가역|경유지).{0,10}(?<!미)(?:확정|결정|변경|제외)"
                r"|[가-힣\dA-Z]역.{0,8}(?:(?<!무)정차|신설|추가|경유).{0,3}(?<!미)(?:확정|결정|제외)|[가-힣\d]역(?:으로|에|이|은)?\s?(?:확정|결정|낙점|제외)"
                r"|(?<!무)(?:정차|경유|(?<!개)(?<!개\s)노선).{0,3}(?<!미)(?:확정|결정)"),
)
PLAN = "제5차 국가철도망"
PLAN_STEPS: tuple[tuple[str, str], ...] = (("확정·고시", r"확정|고시"),)   # '제5차 국가철도망' 전용
# 제목 어디에 있어도 소식이 아닌 말(요구·정치인 발언·행사·분양 홍보)
NOISE = re.compile(r"촉구|건의|요구|요청|호소|서명|결의|간담|토론|세미나|공청회|기자회견|챙기|점검|방문|현장|시찰|만나|면담|총력|박차|앞장|노력|수혜|호재|분양|견본주택|"
                   r"모델하우스|청약|아파트|단지|역세권|집값|들썩|프리미엄|될까|할까|언제|왜\b|\?|인터뷰|칼럼|기고|사설|주년|공약|해야|돼야|의원|의회|논의|협의|송구|안\s?돼|최소화|"
                   r"적기|조기|빠른|대책|맞손|해소|해결|관건|변수|환영|편의|위한|위해|설문|당부|되나|임기\s?내|속도전|청신호|앞둔|앞두|개통\s?시\s|보다")
# 소식 말과 같은 마디에 있을 때만 빼는 말('예타 통과…2031년 착공 목표'는 통과 소식이 맞다)
SOFT = re.compile(r"기대|가능성|전망|검토|추진|목표|우려|필요|약속|예정지|눈앞|임박")
CUT = re.compile(r"\.{2,}|…|⋯|·{2,}|[,“”\"‘’'\[\]|]")


@dataclass
class Cand:
    line: Line
    step: str
    press: set[str] = field(default_factory=set)
    titles: list[tuple[date, str, str]] = field(default_factory=list)   # (날짜, 제목, 주소)

    @property
    def id(self) -> str:
        return f"{self.line.key}|{self.step}"


_BY_NAME = {p.name: p for p in PROJECTS}
_DONE = {"착공": ("착공", "개통"), "개통": ("개통",)}


def codes(x: Line) -> tuple[str, ...]:
    return _BY_NAME[x.project].region_codes if x.project else x.codes


def line_of(title: str) -> Line | None:
    if step_of(LINES[-1], title) and re.search(LINES[-1].pat, title):   # '국가철도망 확정·고시…GTX-D 담겼다'는 계획 고시 소식
        return LINES[-1]
    return next((x for x in LINES if re.search(x.pat, title) and not (x.skip and re.search(x.skip, title))), None)


def _clause(title: str, m: re.Match) -> str:
    """소식 말이 들어 있는 마디(말줄임표·쉼표·따옴표로 나눔)."""
    a = max((c.end() for c in CUT.finditer(title, 0, m.start())), default=0)
    b = CUT.search(title, m.end())
    return title[a:b.start() if b else len(title)]


def step_of(x: Line, title: str) -> str | None:
    if NOISE.search(title) or DENY.search(title):
        return None
    steps = PLAN_STEPS if x.key == PLAN else STEPS
    st = next((k for k, pat in steps for m in [re.search(pat, title)] if m and not SOFT.search(_clause(title, m))), None)
    if st and x.project and _BY_NAME[x.project].status in _DONE.get(st, ()):
        return None
    return st


def candidates(articles: list[dict], today: date, days: int = 3) -> list[Cand]:
    by: dict[str, Cand] = {}
    seen = set()
    for a in sorted(articles, key=lambda a: a["pub"]):
        if not today - timedelta(days=days - 1) <= a["pub"] <= today or a["id"] in seen:
            continue
        seen.add(a["id"])
        p, title = press_of(a["id"]), a.get("title") or ""
        x = line_of(title) if p not in NOT_PRESS else None
        st = step_of(x, title) if x else None
        if not st:
            continue
        c = by.setdefault(f"{x.key}|{st}", Cand(x, st))
        if p not in c.press:
            c.press.add(p)
            c.titles.append((a["pub"], title[:120], a["id"]))
    return sorted((c for c in by.values() if len(c.press) >= MIN_BY.get(c.step, MIN_PRESS)), key=lambda c: c.id)


def fresh(cands: list[Cand], seen: dict[str, str], today: date) -> tuple[list[Cand], dict[str, str]]:
    """(새로 알릴 것, 고친 seen). seen = {노선|소식: 마지막으로 본 날}."""
    new = [c for c in cands if c.id not in seen or (today - date.fromisoformat(seen[c.id])).days > QUIET]
    return new, {**seen, **{c.id: today.isoformat() for c in cands}}


QUERIES = tuple(x.query for x in LINES)
