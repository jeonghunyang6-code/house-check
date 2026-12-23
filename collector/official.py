"""정부 공식 보도자료로 정책 자동 추가 확인 (jobs/policy_news.py, 0082 policy_news.official). 2026-11-02 사용자 요청 ②.

정책브리핑(korea.kr) RSS 의 보도자료 제목에서 같은 종류(collector/policy_news.KINDS)·부동산 말이 있고 날짜가 발표일 ±1일이면 공식 확인.
**2026-11-02 Actions 에서 확인: 정책브리핑 RSS 는 서비스 중단(rssList.do '제공 중단 안내', 피드 주소 404).** 부처 목록 페이지는
국토부 = 307 리디렉트 반복(자동 접속 차단으로 보고 우회하지 않음), 기재부 = 빈 응답, 금융위 = 열림(대출만 해당). 그래서 FEEDS 를 비워
공식 확인을 꺼 둔다('자동' 표시가 남는다). 새 공식 경로를 찾으면 FEEDS 에 넣고 policy_news.yml 수동 실행의 점검 로그로 확인한다.
2026-12-24: 정책브리핑 정책뉴스 API(collector/press.py)가 새 공식 경로. 글마다 부제목(s)·본문(b)이 있어 match 가 부제목까지 본다.
2026-12-11: 금융위 보도자료 목록(FSC_LIST)을 읽어 '대출' 자동 추가만 공식 확인한다(parse_fsc). 국토부·기재부 쪽(토허·규제지역·세금·공급·청약)은 여전히 꺼짐.
"""

from __future__ import annotations

import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from email.utils import parsedate_to_datetime

from collector.policy_news import ACT, KINDS

FEEDS: tuple[str, ...] = ()   # 정책브리핑 RSS 중단(위). 예전 주소: https://www.korea.kr/rss/dept_molit.xml 등 → 404
HOUSING = re.compile(r"주택|부동산|아파트|토지거래|택지|주담대|주택담보|가계대출|양도세|양도소득세|종부세|보유세|취득세|규제지역|조정대상|투기과열|청약|특별공급")
NEAR = 1   # 발표일 ±1일


def parse(xml: bytes, src: str = "") -> list[dict]:
    """RSS 2.0 → [{t, u, d, src}]. 날짜를 못 읽은 항목은 버린다."""
    out = []
    for it in ET.fromstring(xml).iter("item"):
        t, u, p = (it.findtext("title") or "").strip(), (it.findtext("link") or "").strip(), it.findtext("pubDate") or ""
        try:
            d = parsedate_to_datetime(p).date()
        except (TypeError, ValueError):
            continue
        if t:
            out.append({"t": t, "u": u, "d": d.isoformat(), "src": src})
    return out


def fetch(feeds=FEEDS, opener=urllib.request.urlopen) -> tuple[list[dict], list[str]]:
    """모든 피드의 보도자료와, 못 받은 피드의 이유."""
    items, errs = [], []
    for f in feeds:
        try:
            with opener(urllib.request.Request(f, headers={"User-Agent": "house-check/1.0 (+personal)"}), timeout=20) as r:
                items += parse(r.read(), f.rsplit("/", 1)[-1])
        except Exception as e:   # 피드 하나가 막혀도 나머지로 확인
            errs.append(f"{f.rsplit('/', 1)[-1]}: {type(e).__name__} {str(e)[:80]}")
    return items, errs


ACTION = re.compile(ACT + r"|개편|개정|인상|인하|유지|대책|방안|규제")
EXPLAIN = re.compile(r"설명자료|해명|사실은\s?이렇습니다|보도\s?설명|바로잡|카드\s?뉴스|Q&A|인터뷰|기고|"
                     r"(?:대통령|총리|장관|차관|위원장)[^…]{0,6}[\"“‘']")   # 발언 기사(금융위원장 "…")


def match(kind: str, first: date, items: list[dict]) -> dict | None:
    """발표일 ±NEAR 일의 정부 글 중 같은 종류 발표. 해명·설명·발언 글은 뺀다. 종류 말은 **제목**에 있어야 하고(부동산 말·결정 말은 부제목도 됨),
    제목이 '부동산·주택·가계부채 …대책·방안'이면 본문(b)에 있어도 된다(대책 하나에 토허·대출이 같이 들어 있음).
    2026-12-24 실제 글로 점검: 부제목까지 보면 12-02 종부세법 통과에 '공공이 아파트 매입해 장기임대' 글이 붙었다."""
    pat = KINDS.get(kind)
    if not pat:
        return None
    if kind in EXTRA:
        pat = f"{pat}|{EXTRA[kind]}"
    lo, hi = first - timedelta(days=NEAR), first + timedelta(days=NEAR)
    for x in items:
        head = f"{x['t']} {x.get('s') or ''}"
        if not lo <= date.fromisoformat(x["d"]) <= hi or EXPLAIN.search(head) or not HOUSING.search(head) or not ACTION.search(head):
            continue
        if re.search(pat, x["t"]) or (re.search(r"(?:부동산|주택|가계부채).*(?:대책|방안)", x["t"]) and re.search(pat, x.get("b") or "")):
            return x
    return None


LISTS = ("https://www.molit.go.kr/USR/NEWS/m_71/lst.jsp", "https://www.fsc.go.kr/no010101", "https://www.moef.go.kr/nw/nes/nesdta.do")

# 2026-12-11 사용자 '공식 확인 켜기': 금융위 보도자료 목록(Actions 에서 열림, 12-11 확인: 111,510자·날짜 12-09~11). 대출 정책만 해당.
# 국토부 목록은 307 반복(자동 접속 차단으로 보고 우회 안 함), 기재부는 빈 응답이라 넣지 않는다
FSC_LIST = "https://www.fsc.go.kr/no010101"
# 2026-12-11 Actions 시험: 첫 실행은 열렸으나 parse_fsc 가 10건 중 3건만·제목이 깨져 읽힘, 다음 실행은 부처 3곳 모두 시간 초과.
# 실제 목록 모양을 확인하기 전까지 공식 확인에 쓰지 않는다(틀린 '공식 확인'이 붙는 것보다 '자동' 표시가 남는 게 낫다). 수동 실행 점검(probe)은 그대로
FSC_ON = False
_A = re.compile(r'<a[^>]+href="((?:https://www\.fsc\.go\.kr)?/no010101/(\d+)[^"]*)"[^>]*>(.*?)</a>', re.S)
_DATE = re.compile(r"(20\d\d)[.-](\d\d)[.-](\d\d)")
EXTRA = {"대출": r"가계부채|위험가중치|주택담보|가계대출", "공급": r"만\s?(?:\d+\s?)?호"}   # 금융위 보도자료 제목엔 '주담대' 대신 이런 말이 많다


def parse_fsc(body: str) -> list[dict]:
    """금융위 보도자료 목록 HTML → [{t, u, d, src}]. 글 번호마다 첫 링크의 글자(태그 뺌)와 그 뒤 첫 날짜. 모양을 못 읽으면 빈 목록."""
    out, seen = [], set()
    for m in _A.finditer(body):
        no = m.group(2)
        t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(3))).strip()
        if no in seen or len(t) < 6:
            continue
        dm = _DATE.search(body, m.end(), m.end() + 1500)
        if not dm:
            continue
        seen.add(no)
        u = m.group(1) if m.group(1).startswith("http") else "https://www.fsc.go.kr" + m.group(1)
        out.append({"t": t, "u": u, "d": "-".join(dm.groups()), "src": "fsc"})
    return out


def fetch_lists(opener=urllib.request.urlopen) -> tuple[list[dict], list[str]]:
    """부처 보도자료 목록(지금은 금융위 1·2쪽)."""
    items, errs = [], []
    for pg in (1, 2):
        u = FSC_LIST + (f"?curPage={pg}" if pg > 1 else "")
        try:
            with opener(urllib.request.Request(u, headers={"User-Agent": "house-check/1.0 (+personal)"}), timeout=20) as r:
                items += parse_fsc(r.read().decode("utf-8", "replace"))
        except Exception as e:
            errs.append(f"fsc {pg}: {type(e).__name__} {str(e)[:80]}")
    return items, errs


def probe(opener=urllib.request.urlopen) -> None:
    """부처 보도자료 목록 페이지가 열리는지·제목 모양(점검용, RSS 가 2026 중단됨)."""
    for u in LISTS:
        try:
            with opener(urllib.request.Request(u, headers={"User-Agent": "house-check/1.0 (+personal)"}), timeout=20) as r:
                body = r.read().decode("utf-8", "replace")
            print(f"  {u}: {len(body):,}자")
            for m in re.findall(r"<a[^>]+href=\"([^\"]{5,200})\"[^>]*>\s*([^<]{8,120})</a>", body)[:25]:
                print("    …", m[1].strip()[:70], "|", m[0][:100])
            for m in sorted(set(re.findall(r"20\d\d[.-]\d\d[.-]\d\d", body)))[-5:]:
                print("    날짜", m)
            i = body.find("/no010101/")
            if "fsc" in u and i >= 0:   # 목록 모양 점검(2026-12-11 parse_fsc 맞추기)
                print("    HTML", re.sub(r"\s+", " ", body[max(0, i - 600): i + 2400]))
        except Exception as e:
            print(f"  {u}: {type(e).__name__} {str(e)[:80]}")


if __name__ == "__main__":   # 피드 점검(policy_news.yml 수동 실행 때): 피드마다 받은 건수와 최근 제목
    probe()
    fl, fe = fetch_lists()
    print(f"금융위 보도자료 목록 {len(fl)}건" + (f", 못 받음: {'; '.join(fe)}" if fe else ""))
    for x in fl[:10]:
        print("  ", x["d"], x["t"][:60], x["u"][-40:])
    got, bad = fetch()
    print(f"보도자료 {len(got)}건, 못 받은 피드 {len(bad)}")
    for e in bad:
        print("  ✗", e)
    for x in sorted(got, key=lambda x: x["d"], reverse=True)[:8]:
        print("  ", x["d"], x["src"], x["t"][:60])
