"""정책 마감일 감시(2026-12-24 사용자 '마감일 감시'): policy.UPCOMING 의 날짜가 다가오면 그 주제만 따로 뉴스를 찾는다.

전엔 만료일이 지난 뒤에야 금요일 요약에 '정책 일정 지남'으로 떴다. 여기서는
  - 날짜 🔧30일 전부터 날짜 뒤 🔧60일까지, WATCH 의 검색어로 후속 발표(유지·연장·시행)를 찾고
  - 서로 다른 언론사 3곳 이상(policy_news.MIN_PRESS)이 결정 문장으로 쓰면 '후속 발표 후보'로 한 번 알린다
  - 못 찾은 채 7일 전·날짜 지남이면 한 번씩 알린다
계산기 숫자는 바꾸지 않는다. 확인 뒤 collector/policy.py 를 고치고 UPCOMING 에서 빼면 감시도 끝난다.
화면: 계산에 쓰는 값(calc)의 날짜가 지났는데 UPCOMING 에 남아 있으면 예산 카드에 '확인 필요'(calc_dues()).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from collector.policy import UPCOMING
from collector.policy_news import DENY, FRESH, LEGIS, MIN_PRESS, SPLIT, STALE, press_of
from collector.provenance import NOT_PRESS

LEAD, TAIL, REMIND = 30, 60, 7   # 🔧 며칠 전부터 · 며칠 뒤까지 · 못 찾았을 때 며칠 전에 알림


@dataclass(frozen=True)
class Watch:
    word: str                   # UPCOMING 제목에 들어 있는 말(그 일정 하나만 가리켜야)
    queries: tuple[str, ...]
    must: tuple[str, ...]       # 결정 문장 안에 모두 있어야 하는 말(정규식)
    title: str                  # 제목에 있어야 하는 말(본문 한 줄에 스친 기사 빼기)
    near: tuple[str, ...] = ()  # 제목·요약문 어디든 있어야 하는 말
    calc: str = ""              # 예산 계산에 쓰는 값이면 화면에 보일 이름
    since: date | None = None   # 이날부터 나온 기사만(그 전 발표는 이미 확인함)
    skip: str = ""              # 결정 문장에서 뺄 말
    start: bool = False         # True = 그날부터 시행(그날이 되면 확인 필요), False = 그날까지 유효(다음 날부터)


TOH = r"토지거래\s?허가|토허"
NEXT = r"내년|2027|상반기|하반기|6월\s?(?:말|30일)|12월\s?(?:말|31일)|연말"
WATCH: tuple[Watch, ...] = (
    # 지방 유예 연장 기사가 많아 '수도권'과 3%·3단계·100% 가 같이 나오는 기사만
    Watch("스트레스 금리 3% 유지 기한", ("수도권 스트레스 금리 3% 내년 상반기", "스트레스 DSR 내년 상반기", "스트레스 DSR 하반기 수도권", "은행연합회 스트레스 금리 고시"),
          (r"스트레스",), r"DSR|스트레스|대출|주담대|가계\s?빚|LTV", (NEXT, r"수도권", r"3(?:\.0)?\s?%|3단계|100%"), calc="대출 심사에 더하는 금리 3%",
          # 2026-12-10 가계부채 점검회의: 수도권 3.0%·적용비율 100% 유지, 상반기 금리는 12월 말 은행연합회 고시(메가경제·SR타임스·쿠키뉴스·브릿지경제·뉴스핌 확인)
          # → 그 방침 기사가 아니라 고시 기사를 기다린다. '이달 말 고시한다' 같은 예고 문장은 뺌
          since=date(2026, 12, 24), skip=r"예정|이달\s?말|이달\s?중|월\s?말\s?은행연합회"),
    # 2026-12-11 사전예고(1-25 시행 예정)는 확인함 → 의견 수렴(12-31) 뒤 확정·시행 기사를 기다린다. 새해 달라지는 제도 기사는 25일·세칙·확정이 없으면 뺌
    Watch("DSR 소득 산정 변경", ("DSR 소득 산정 시행", "DSR 소득산정 1월 25일"),
          (r"DSR|총부채원리금", r"소득", r"평균|산정|인정"), r"DSR|소득|연봉|성과급|대출|주담대", (r"시행", r"25일|세칙|확정"), calc="소득을 2·3년 평균으로 보는 규칙",
          since=date(2027, 1, 1), skip=r"예고|의견\s?수렴|추진", start=True),
    Watch("강남3구·용산 아파트 토허(서울시 지정)", ("강남3구 용산 토지거래허가 연장 서울시", "토지거래허가구역 서울시 도시계획위원회"),
          (TOH,), rf"(?:{TOH}).*(?:강남|용산|서울시)|(?:강남|용산|서울시).*(?:{TOH})", (r"서울시|도시계획위원회|도계위", r"강남\s?3구|용산")),
    Watch("서울 전역·경기 12곳 아파트 토허 연장분", ("서울 전역 토지거래허가구역 연장", "서울 전역 토지거래허가구역 해제"),
          (TOH,), TOH, (r"서울\s?(?:시\s?)?전역|서울\s?전\s?지역|경기\s?(?:도\s?)?12",)),
    Watch("토허 실거주 의무 유예", ("토지거래허가 실거주 의무 유예 연장",), (r"유예",), rf"{TOH}|실거주", (TOH, r"실거주")),
    Watch("용인 기흥·화성 동탄·구리 토허", ("동탄 기흥 구리 토지거래허가구역 연장", "동탄 토지거래허가구역 해제"), (TOH,), TOH, (r"동탄|기흥|구리시",)),
    Watch("생애최초 주택 취득세 감면", ("생애최초 취득세 감면 연장",), (r"취득세",), r"취득세|생애\s?최초", (r"생애\s?최초", r"감면"), calc="생애최초 취득세 감면"),
)


@dataclass
class Due:
    d: date
    kind: str
    title: str
    w: Watch
    press: set[str] = field(default_factory=set)
    arts: list[tuple[date, str, str]] = field(default_factory=list)   # (날짜, 제목, 주소)

    @property
    def found(self) -> bool:
        return len(self.press) >= MIN_PRESS

    def past(self, today: date) -> bool:
        return today >= self.d if self.w.start else today > self.d


def watch_of(title: str) -> Watch | None:
    return next((w for w in WATCH if w.word in title), None)


def active(today: date, upcoming=UPCOMING) -> list[Due]:
    """지금 지켜볼 일정(LEAD 일 전 ~ TAIL 일 뒤), 날짜순."""
    out = [Due(d, k, t, watch_of(t)) for d, k, t, _ in upcoming if -TAIL <= (d - today).days <= LEAD]
    return sorted((x for x in out if x.w), key=lambda x: x.d)


KEEP = re.compile(r"(유지|연장|적용|시행|인상|인하|상향|하향|폐지|재지정|지정|고시)\s?(?:된다|한다|하기로|키로|했다|됐다|하고|하며|되며|될\s?예정|할\s?예정|…|\.\.\.|$)")


def hit(w: Watch, title: str, text: str) -> bool:
    """제목이 그 주제이고, 요약문에 near 말이 모두 있고, 주제 말이 있는 결정 문장이 하나라도 있는지(전망·요구·지난 일 문장은 뺌)."""
    if not re.search(w.title, title) or not all(re.search(p, f"{title} {text}") for p in w.near):
        return False
    for s in (title, *SPLIT.split(text)):
        if all(re.search(p, s) for p in w.must) and not (w.skip and re.search(w.skip, s)) and not STALE.search(s) and (FRESH.search(s) or KEEP.search(s) or LEGIS.search(s)):
            return True
    return False


def collect(x: Due, articles: list[dict], today: date) -> Due:
    """기사 → x.press·x.arts. 날짜 LEAD 일 전 이후 기사만, 언론사마다 한 번."""
    since = max(min(x.d, today) - timedelta(days=LEAD), x.w.since or date.min)
    for a in sorted(articles, key=lambda a: a["pub"]):
        p = press_of(a["id"])
        title = a.get("title") or ""
        if a["pub"] < since or p in NOT_PRESS or p in x.press or DENY.search(title):
            continue
        if hit(x.w, title, a["text"]):
            x.press.add(p)
            x.arts.append((a["pub"], (title or a["text"])[:120], a["id"]))
    return x


def note(x: Due, today: date, sent: list[str]) -> str | None:
    """지금 보낼 알림 종류: 'found' 후속 발표 후보 / 'soon' 7일 전인데 못 찾음 / 'past' 지났는데 못 찾음. 종류마다 한 번."""
    if x.found:
        return None if "found" in sent else "found"
    if x.past(today):
        return None if "past" in sent or "found" in sent else "past"
    if (x.d - today).days <= REMIND:
        return None if "soon" in sent or "found" in sent else "soon"
    return None


def calc_dues(upcoming=UPCOMING) -> list[list[str]]:
    """화면용: 예산 계산에 쓰는 값의 기한 [[날짜, 이름, 'start'|'end']]. 지났는지는 화면이 그날 날짜로 본다(사이트를 새로 안 만들어도 맞게)."""
    return [[d.isoformat(), w.calc, "start" if w.start else "end"] for d, _, t, _ in sorted(upcoming) if (w := watch_of(t)) and w.calc]
