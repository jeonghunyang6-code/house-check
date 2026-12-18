"""KB부동산 데이터허브 주간 시장동향(매수우위지수).

호출 (2026-12-18 실제 응답으로 확인):
  GET https://data-api.kbland.kr/bfmstat/weekMnthlyHuseTrnd/maktTrnd?메뉴코드=01&월간주간구분코드=02
  응답: {"dataBody": {"resultCode": 11000, "data": {"날짜리스트": ["20030701", ...],
         "데이터리스트": [{"지역코드": "1100000000", "지역명": "서울",
                           "dataList": [{"기준날짜": "20261214", "매수우위지수": 42.3, "매수자많음": 3.6, "매도자많음": 61.3, "비슷함": 35.1}, ...]}]}}}
  한 번에 25개 광역 지역 × 2003-07 이후 전체 주(약 4MB). 검증: 2026-12-14 서울 42.3, 강남11개구 38.0.

공식 공개 API 가 아니라 데이터허브 화면이 쓰는 주소다(이용약관에 자동 수집 금지 조항 없음, 2026-12-18 사용자 확인).
그래서: 자기 이름을 밝히는 User-Agent(브라우저 흉내 금지), 실행마다 1회, 403·429·연결 끊김이면 재시도 없이 멈춘다.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date

from collector.sources.molit import ApiError, QuotaExceeded

URL = "https://data-api.kbland.kr/bfmstat/weekMnthlyHuseTrnd/maktTrnd"
UA = "house-check/1.0 (personal research; weekly)"
REGIONS = ("전국", "수도권", "서울", "강남11개구", "강북14개구", "경기", "인천")


@dataclass(frozen=True)
class Week:
    region: str
    week_date: date
    value: float
    more_pct: float | None
    less_pct: float | None


def parse(body: dict, regions: tuple[str, ...] = REGIONS) -> list[Week]:
    db = body.get("dataBody") or {}
    if str(db.get("resultCode")) != "11000":
        raise ApiError(f"KB 응답 코드 {db.get('resultCode')}")
    out = []
    for row in (db.get("data") or {}).get("데이터리스트") or []:
        if row.get("지역명") not in regions:
            continue
        for x in row.get("dataList") or []:
            v, d = x.get("매수우위지수"), x.get("기준날짜")
            if v is None or not d:
                continue
            out.append(Week(row["지역명"], date(int(d[:4]), int(d[4:6]), int(d[6:8])), round(float(v), 2),
                            None if x.get("매수자많음") is None else round(float(x["매수자많음"]), 2),
                            None if x.get("매도자많음") is None else round(float(x["매도자많음"]), 2)))
    return out


def fetch_buyer(timeout: int = 60) -> list[Week]:
    q = urllib.parse.urlencode({"메뉴코드": "01", "월간주간구분코드": "02"})
    req = urllib.request.Request(f"{URL}?{q}", headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise QuotaExceeded(f"KB 데이터허브가 막음 (HTTP {e.code}) — 멈춤") from None
        raise ApiError(f"KB HTTP {e.code}") from None
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        raise ApiError(f"KB 연결 실패: {e.__class__.__name__}") from None
    return parse(body)
