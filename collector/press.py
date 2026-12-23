"""정책브리핑(korea.kr) 정책뉴스 Open API → 정부가 직접 쓴 발표 글 목록 (공공데이터포털 15095335 '문화체육관광부_정책브리핑_정책뉴스_API', 활용 신청 필요).

2026-12-24 사용자 '정부 발표 연결'. 2026-07 정책브리핑 RSS 가 끝나 collector/official.py 의 공식 확인이 한 건도 안 된 것을 대신한다.
2026-12-24 Actions 점검: 보도자료 주소(pressReleaseService·pressReleaseService2)는 '서비스가 없거나 폐기됨'(코드 12),
정책뉴스(policyNewsService2/policyNewsList2)는 살아 있고 '등록되지 않은 서비스키'(코드 30) = 활용 신청만 하면 됨.
2026-12-24 활용 신청 뒤 실제 응답 확인: 칸 이름(NewsItem·Title·SubTitle1~3·DataContents·OriginalUrl·ApproveDate·MinisterCode)과 startDate·endDate 가 맞고, 사흘에 23건.
칸 이름이 달라 한 건도 못 읽으면 PressError 로 알리고 '공식 발표 없음'으로 읽지 않는다.
키는 환경 변수 DATA_GO_KR_SERVICE_KEY 에서만 읽고 출력·로그에 남기지 않는다(주소를 찍지 않음).
한 번에 🔧3일까지로 나눠 부른다. 신청 전·막힘(401·403·429)이면 바로 멈춘다(다시 시도·우회 없음).

    python -m collector.press        # 점검: 받은 건수·칸 이름·부동산 제목 몇 개만 찍는다(DB·알림 없음)
"""

from __future__ import annotations

import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta

URL = "https://apis.data.go.kr/1371000/policyNewsService2/policyNewsList2"
SPAN = 3   # 한 번에 부르는 날 수
TRIES = 3
_DATES = (re.compile(r"(?P<y>20\d\d)[-./]?(?P<m>\d\d)[-./]?(?P<d>\d\d)"), re.compile(r"(?P<m>\d\d)/(?P<d>\d\d)/(?P<y>20\d\d)"))


class PressError(RuntimeError):
    """못 받음(까닭만, 주소·키 없음). 부르는 쪽은 뉴스만으로 계속한다."""


def day(s: str | None) -> str | None:
    """'12/18/2026 11:00:00' · '2026-12-18' · '20261218' → '2026-12-18'."""
    for p in reversed(_DATES):
        m = p.match((s or "").strip())
        if m:
            try:
                return date(int(m["y"]), int(m["m"]), int(m["d"])).isoformat()
            except ValueError:
                return None
    return None


def _text(s: str | None) -> str:
    import html
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s or "")))).strip()


def parse(xml: bytes) -> list[dict]:
    """응답 XML → [{t 제목, s 부제목, b 본문 글자, u 주소, d 날짜, src 부처}]. 오류 응답이면 PressError."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        raise PressError("응답이 XML 이 아님") from None
    code = (root.findtext(".//resultCode") or root.findtext(".//returnReasonCode") or "").strip()
    if code not in ("", "0", "00", "000"):
        msg = (root.findtext(".//returnAuthMsg") or root.findtext(".//resultMsg") or "").strip()
        raise PressError(f"결과 코드 {code} {msg[:60]}" + (" → 공공데이터포털 활용 신청 확인" if code in ("20", "30") else ""))
    out = []
    for it in root.iter("NewsItem"):
        g = lambda k: it.findtext(k)
        t, d = _text(g("Title")), day(g("ApproveDate"))
        if t and d:
            out.append({"t": t, "s": _text(" ".join(g(f"SubTitle{i}") or "" for i in (1, 2, 3))), "b": _text(g("DataContents")),
                        "u": (g("OriginalUrl") or "").strip(), "d": d, "src": _text(g("MinisterCode"))})
    return out


def _why(e, key: str) -> str:
    """오류 응답 글자 앞부분. 키가 섞여 나올 수 있어 원문·인코딩한 꼴 모두 가린다."""
    try:
        t = _text(e.read(2000).decode("utf-8", "replace"))
    except OSError:
        return ""
    for k in {key, urllib.parse.quote(key, safe=""), urllib.parse.quote_plus(key), urllib.parse.unquote(key)}:
        t = t.replace(k, "***") if k else t
    return f" [{t[:160]}]" if t else ""


def _get(start: date, end: date, opener=urllib.request.urlopen, sleep=time.sleep) -> bytes:
    key = os.environ.get("DATA_GO_KR_SERVICE_KEY", "")
    if not key:
        raise PressError("DATA_GO_KR_SERVICE_KEY 없음")
    q = urllib.parse.urlencode({"serviceKey": key, "startDate": f"{start:%Y%m%d}", "endDate": f"{end:%Y%m%d}"})
    req = urllib.request.Request(f"{URL}?{q}", headers={"User-Agent": "house-check/1.0 (+personal)"})
    for i in range(TRIES):
        try:
            with opener(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:   # 거절은 다시 시도하지 않는다
            raise PressError(f"HTTP {e.code}" + (" → 공공데이터포털 활용 신청 확인" if e.code in (401, 403) else "") + _why(e, key)) from None
        except OSError as e:   # 연결 끊김만 다시(포털이 가끔 끊음)
            why = type(getattr(e, "reason", e)).__name__
        if i < TRIES - 1:
            sleep(5 * (i + 1))
    raise PressError(f"연결 실패({why})")


def fetch(start: date, end: date, opener=urllib.request.urlopen, sleep=time.sleep) -> list[dict]:
    """start~end 보도자료. 한 구간이라도 못 받으면 PressError(반만 받고 '공식 발표 없음'으로 읽는 일을 막는다)."""
    out, a = [], start
    while a <= end:
        b = min(end, a + timedelta(days=SPAN - 1))
        out += parse(_get(a, b, opener, sleep))
        a = b + timedelta(days=1)
    if not out:
        raise PressError("읽은 글 0건(칸 이름이 바뀌었는지 확인)")
    return out


def main() -> int:
    """점검: 최근 사흘을 읽고, 정책 이력의 최근 발표마다 정부 글이 맞게 붙는지·뉴스 잘못 잡힌 날엔 안 붙는지 본다."""
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from collector.official import HOUSING, match
    from collector.policy import EVENTS
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    try:
        items = fetch(today - timedelta(days=2), today)
    except PressError as e:
        print(f"못 받음 {e}")
        return 2
    print(f"최근 사흘 {len(items)}건, 부처 {len({x['src'] for x in items})}곳")
    noise = [(date(2026, 11, 6), "대출"), (date(2026, 11, 6), "토허"), (date(2026, 11, 6), "규제지역"), (date(2026, 12, 9), "토허"),
             (date(2026, 12, 13), "세금"), (date(2026, 12, 14), "세금"), (date(2026, 12, 16), "세금")]
    jobs = [(d, k, t[:34], "발표") for d, k, t, _ in EVENTS if today - timedelta(days=240) <= d <= today] + [(d, k, "", "잘못 잡힌 뉴스") for d, k in noise]

    def one(j):
        d, k, t, w = j
        try:
            got = fetch(d - timedelta(days=1), d + timedelta(days=1))
        except PressError as e:
            return f"{w} {d} {k} {t} → 못 받음 {e}"
        m = match(k, d, got)
        near = [] if m else [x["t"][:44] for x in got if HOUSING.search(x["t"] + " " + x["s"])][:4]
        return f"{w} {d} {k} {t} → " + (f"O {m['d']} {m['src']} | {m['t'][:60]}" if m else f"X ({len(got)}건) {near}")
    with ThreadPoolExecutor(3) as ex:
        for line in ex.map(one, jobs):
            print(" ", line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
