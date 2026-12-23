"""정책 발표 감지: 네이버 뉴스 제목·요약문에서 '새로 결정된' 부동산 정책을 찾아 후보로 올린다 (jobs/policy_news.py → policy_news 0067).

2026-10-20 동탄·기흥·구리 규제(6-30 발표)가 정책 이력에 빠진 일로 만듦. 자동으로 정책 이력(collector/policy.py)에 넣지 않는다:
기사만으로는 대상 지역·효력일을 틀리게 읽을 수 있어 사람이 확인한 뒤 policy.py 에 넣는다.

판정은 문장 단위(기사 본문은 열지 않음):
  결정 문장 = 정책 종류 말 + 결정 동사(지정한다·지정하기로·해제됐다·시행한다고 …) + 날짜 단서(기사 날·전날의 'N일', 이날·내일, '~부터')
              + 지난 일·추측 말(지난해·이후·검토·가능성·요구 …)이 없음
  후보 = 같은 종류의 결정 기사가 서로 다른 언론사 3곳 이상 🔧(2026-10-21 과거 발표 3건·최근 기사로 시험해 정함)
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from collector.policy import EVENTS, SEOUL
from collector.provenance import NOT_PRESS, outlet
from collector.regions import REGIONS

KINDS = {
    "토허": r"토지거래\s?허가|토허",
    "규제지역": r"조정대상지역|투기과열지구|규제지역",
    "대출": r"LTV|DSR|주담대|주택담보대출|대출\s?한도|대출\s?규제",
    "세금": r"양도세|양도소득세|종부세|종합부동산세|보유세|취득세|세제\s?개편",
    "공급": r"공급\s?대책|공급\s?확대\s?방안|공급\s?방안|신규\s?택지|용적률",
    # 2026-12-11 사용자: 첫 매수자에게 바로 영향 주는 청약 규칙. '청약' 한 낱말은 단지 분양 기사(○○ 1순위 청약 접수 시행)에도 나와 규칙 말만
    "청약": r"청약\s?(제도|가점|자격|요건|규칙|개편)|특별\s?공급\s?(제도|요건|비율|물량)|생애\s?최초\s?특별\s?공급|신혼부부\s?특별\s?공급|"
            r"가점제|추첨제\s?(비율|물량)|1순위\s?(요건|자격)|전매\s?제한\s?(기간|완화|강화|폐지)|분양가\s?상한제|무순위\s?청약\s?(제도|요건|개편)|"
            r"주택공급에\s?관한\s?규칙",
}
# 2026-12-04: 통과·가결·공포 추가 — 12-02 종부세법 개정안 국회 통과 기사를 못 잡음(세금·대출 법은 국회를 거쳐야 확정)
ACT = r"지정|해제|연장|확대|축소|강화|완화|상향|하향|시행|도입|폐지|유예|재시행|중과|발표|확정|의결|통과|가결|공포"
# '지정한다·지정하기로·지정키로·지정했다·지정됐다·지정한다고·시행된다' 꼴. '지정된 지·지정했지만' 은 안 걸린다
FRESH = re.compile(rf"({ACT})\s?(한다|된다|하기로|키로|했다|됐다|한다고|했다고|된다고|됐다고|할\s?방침|하겠다)")
STALE = re.compile(r"앞서|지난해|작년|지난\s?\d+월|올해\s?\d+월|지난달|이후|이래|당시|지났|검토|가능성|요구|촉구|전망|관측|거론|기로|여부|충족|"
                   r"우려|논의|할지|할까|될까|될지|듯|만약|주장|제안|요청|건의|촉각|했지만|됐지만|에도|"
                   r"되면|하면|돼야|해야|불발|무산|부결|계류|난항|진통|험난|발의|상정|소위")   # 2026-12-04: 국회 단계 말(통과 전·조건)
# 국회 통과 제목('[속보] 종부세법 개정안 국회 본회의 통과…')은 날짜·어미가 없어도 그날 결정으로 본다(기사 날짜 = 통과 날)
LEGIS = re.compile(r"(국회|본회의)\s?(를|에서)?\s?(통과|가결)")
SOON = re.compile(r"오늘|내일|이날|부터")
# 아파트 실수요와 먼 토허(외국인·그린벨트·산단 개발 예정지)는 문장째 뺀다
OFF = re.compile(r"외국인|그린벨트|자연녹지|산단|산업단지|사업지구|개발\s?예정지|개발사업|경제자유구역|국방")
# 2026-11-09: '25억 초과 대출 금지?…국토부 "허위 사실, 수사 의뢰"' 같은 소문 해명 기사가 대출·토허·규제지역 후보 3건으로 잡힘 → 기사째 뺀다
DENY = re.compile(r"허위|사실\s?무근|사실\s?(이\s?)?아니|사실\s?아냐|가짜\s?뉴스|지라시|루머|풍문|괴담|수사\s?의뢰")
# 2026-11-09: 신도시 예정지 주변 '땅' 허가구역(11-03 경기 89% 해제)이 토허 후보로 잡힘 → 토허 종류에서만 뺀다(공급 신규택지 발표는 그대로).
# '택지' 하나로는 안 거른다: 목동 택지개발지구처럼 진짜 아파트 토허 이름에도 들어감
TOH_OFF = re.compile(r"공공주택\s?지구|택지\s?(?:예정지|주변|인근)")
# 2026-12-11: '울산시, 강동관광단지 토지거래허가구역 재지정' 이 서울 강동구 토허로 자동 추가됨 → 비수도권 지명이 있고 수도권 말이 없는
# 문장·제목은 지역 규제(토허·규제지역)에서 뺀다. '광주' 는 경기 광주와 겹쳐 '광주광역시' 만
LOCAL = re.compile(r"부산|대구|대전|울산|세종|광주광역|강원|충북|충남|충청|전북|전남|전라|경북|경남|경상|제주|창원|김해|포항|구미|청주|천안|전주|"
                   r"여수|순천|고흥|목포|강릉|원주|춘천|아산|경주|거제|양산|진주")
CAPITAL = re.compile(r"서울|경기|인천|수도권")
REGIONAL = ("토허", "규제지역")
SPLIT = re.compile(r"(?<=[.!?])\s+|\.\.\.|…")
MIN_PRESS = 3        # 🔧 서로 다른 언론사 수
NEAR_KNOWN = 10      # 이미 아는 사건(EVENTS)과 같은 종류로 ±10일 안이면 '이미 있음'


AMBIG = {"광주", "중원", "남동", "강화", "동안", "수정", "연수", "수지", "만세", "소사", "상록", "단원", "장안", "중랑"}   # 흔한 낱말과 같은 줄임


def _aliases() -> list[tuple[str, str]]:
    """'서울 강남구' → 강남구·강남, '경기 화성시 동탄구' → 동탄구·동탄. 두 글자 미만 줄임은 버린다(중·서·동 …)."""
    out = []
    for code, name in REGIONS.items():
        if not code.startswith(("11", "41", "28")):
            continue
        last = name.split()[-1]
        if len(last) >= 3:   # 중구·서구·동구 같은 두 글자는 다른 말에 섞여 버린다
            out.append((last, code))
        stem = last[:-1] if last[-1] in "시구군" else last
        if len(stem) >= 2 and stem not in AMBIG:
            out.append((stem, code))
    return sorted(out, key=lambda x: -len(x[0]))


ALIASES = _aliases()
SEOUL_ALL = re.compile(r"서울\s?전역|서울\s?전\s?지역|서울\s?25개\s?(자치)?구")


def regions(sentence: str) -> set[str]:
    got = set(SEOUL) if SEOUL_ALL.search(sentence) else set()
    for a, code in ALIASES:
        if re.search(rf"(?<![가-힣]){a}", sentence):   # '투기과열지구로' 의 '구로' 같은 낱말 속 글자는 빼기
            got.add(code)
    return got


def decisions(text: str, pub: date) -> dict[str, set[str]]:
    """기사 글자 → {정책 종류: 언급 지역 코드}. 결정 문장이 없으면 빈 사전."""
    days = {pub.day, (pub - timedelta(days=1)).day}
    months = {pub.month, pub.month % 12 + 1}
    day_re = re.compile(r"(?<!\d)(" + "|".join(str(d) for d in days) + r")일")
    out: dict[str, set[str]] = {}
    for s in SPLIT.split(text):
        legis = LEGIS.search(s)
        if STALE.search(s) or OFF.search(s) or not (FRESH.search(s) or legis) or not (day_re.search(s) or SOON.search(s) or legis):
            continue
        if any(int(m) not in months for m in re.findall(r"(\d{1,2})월\s?\d{1,2}일", s)):   # '7월 1일부터 지정했다'(10월 기사) = 지난 일
            continue
        local = LOCAL.search(s) and not CAPITAL.search(s)
        for k, pat in KINDS.items():
            if k == "토허" and TOH_OFF.search(s):
                continue
            if k in REGIONAL and local:
                continue
            if re.search(pat, s):
                out.setdefault(k, set()).update(regions(s))
    return out


@dataclass
class Cand:
    kind: str
    first: date
    press: set[str] = field(default_factory=set)
    titles: list[tuple[date, str, str]] = field(default_factory=list)   # (날짜, 글, 주소)
    region_hits: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    known: str | None = None

    def region_codes(self) -> list[str]:
        """두 기사 이상에서 나온 지역만(한 기사만 말한 지역은 잡음이 많다)."""
        return sorted(c for c, n in self.region_hits.items() if n >= 2)


def press_of(url: str) -> str:
    """언론사 = 등록 도메인(collector/provenance.outlet). 2026-12-11: 전엔 m.·www. 만 떼서 m.fnnews.com·biz.fnnews.com 이 2곳으로 셌다."""
    return outlet(url)


def headline_ok(kind: str, title: str) -> bool:
    """제목 자체가 그 종류 정책 기사인지(본문 한 줄에 스친 기사는 아님). 지역 규제는 비수도권 제목 제외."""
    if not re.search(KINDS[kind], title or ""):
        return False
    return not (kind in REGIONAL and LOCAL.search(title) and not CAPITAL.search(title))


HEAD_ACT = re.compile(ACT + r"|유지|개정|국회|국무회의|대책|방안")


def announce_title(kind: str, titles: list[str]) -> str | None:
    """제목 자체가 그 종류의 발표인 첫 기사 제목(2026-12-24: 12-13~14 '재산세 비중 OECD 1위' 해설 기사 25곳이 세금 후보로 올라옴)."""
    return next((t for t in titles if headline_ok(kind, t) and HEAD_ACT.search(t)), None)


def candidates(articles: list[dict], today: date, days: int = 3) -> list[Cand]:
    """최근 days 일 기사 → 종류별 후보(언론사 MIN_PRESS 곳 이상). 아는 사건과 겹치면 known 에 그 제목."""
    by: dict[str, Cand] = {}
    seen = set()
    for a in sorted(articles, key=lambda a: a["pub"]):
        if not today - timedelta(days=days - 1) <= a["pub"] <= today or a["id"] in seen:
            continue
        seen.add(a["id"])
        if DENY.search(a.get("title") or "") or DENY.search(a["text"]):
            continue
        p = press_of(a["id"])
        if p in NOT_PRESS:   # 포털 주소면 원래 언론사를 알 수 없어 세지 않는다
            continue
        title = a.get("title") or ""
        for k, regs in decisions(a["text"], a["pub"]).items():
            if k in REGIONAL and LOCAL.search(title) and not CAPITAL.search(title):   # 제목이 비수도권 기사(본문 문장만 걸린 경우)
                continue
            c = by.setdefault(k, Cand(k, a["pub"]))
            if p in c.press:
                continue
            c.press.add(p)
            c.titles.append((a["pub"], (a.get("title") or a["text"])[:160], a["id"]))   # 화면·알림은 기사 제목만(2026-11-02)
            for r in regs:
                c.region_hits[r] += 1
    out = []
    for c in by.values():
        if len(c.press) < MIN_PRESS or not announce_title(c.kind, [t for _, t, _ in c.titles]):
            continue
        if c.kind in ("토허", "규제지역") and not c.region_hits:   # 지역 규제는 수도권 시군구가 나와야(대전·세종 등 지방 토허 제외)
            continue
        for d, k, t, _ in EVENTS:
            if k == c.kind and abs((d - c.first).days) <= NEAR_KNOWN:
                c.known = f"{d} {t}"
        out.append(c)
    return sorted(out, key=lambda c: (c.first, c.kind))

# 매일 부르는 검색어(최신순). 종류마다 지정·해제·발표 쪽 말을 섞는다
QUERIES = ("토지거래허가구역 지정", "토지거래허가구역 해제", "토지거래허가구역 연장", "조정대상지역 지정", "투기과열지구 지정", "규제지역 해제",
           "부동산 대책 발표", "주택담보대출 규제 발표", "LTV DSR 규제", "양도세 중과", "부동산 세제 개편", "주택 공급 대책 발표",
           # 2026-12-04: 종부세·국회 통과 검색어가 없어 12-02 종부세법 통과 기사가 거의 안 들어옴
           "종부세 개정", "부동산 세법 국회 통과",
           # 2026-12-11: 청약 규칙(생애최초·신혼 특공, 가점제, 1순위 요건)
           "청약 제도 개편", "주택공급에 관한 규칙 개정", "특별공급 요건")
