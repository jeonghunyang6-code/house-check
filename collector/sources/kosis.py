"""통계청 KOSIS Open API (통계자료 조회).

호출 (2026-10-12 실제 응답으로 확인, 키는 환경 변수 KOSIS_API_KEY):
  GET https://kosis.kr/openapi/Param/statisticsParameterData.do
      ?method=getList&apiKey=&format=json&jsonVD=Y&orgId=101&tblId=<표>&itmId=<항목>&objL1=<분류>
      &prdSe=M&startPrdDe=YYYYMM&endPrdDe=YYYYMM
  응답: [{"PRD_DE": "202608", "DT": "2.7", "ITM_NM": "실업률", "C1_NM": "계", ...}, ...]
        오류는 {"err": "30", "errMsg": "데이터가 존재하지 않습니다."} 같은 객체
  itmId·objL1 을 ALL 로 크게 요청하면 연결이 끊기는 일이 있었다 → 필요한 항목만 요청한다.

키는 출력·로그·예외 메시지에 싣지 않는다.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from collector.sources.molit import ApiError, QuotaExceeded

URL = "https://kosis.kr/openapi/Param/statisticsParameterData.do"


@dataclass(frozen=True)
class Series:
    tbl_id: str
    itm_id: str
    objs: tuple[str, ...]      # objL1, objL2, ... 분류 코드
    org_id: str = "101"
    year_to_date: bool = False  # 월별 누계(1월부터 쌓인 값) → 달별 값으로 바꾼다


_A, _B, _C, _D = "13102766969A", "13102766969B.0006", "13102766969C.0007", "13102766969D.0008"   # 착공: 구분, 아파트×3
_PA, _PB, _PC, _PD = "13102871090A", "13102871090B.0006", "13102871090C.0007", "13102871090D.0009"  # 인허가
SERIES = {
    # 계절조정 경제활동인구 총괄 > 계 > 실업률(%). 2000-01 부터 (G5, B4 ③)
    "unemployment_sa": Series("DT_1DA9001S", "T80", ("00",)),
    # F2 (📖 p.54~56) 국토교통부 주택유형별 주택건설 착공실적(월계) > 아파트, 호. 2011-01 부터
    "starts_sudo": Series("DT_MLTM_5387", "13103766969T1", (f"{_A}.0002", _B, _C, _D), "116"),
    "starts_seoul": Series("DT_MLTM_5387", "13103766969T1", (f"{_A}.0003", _B, _C, _D), "116"),
    # 전체 주택(다가구는 동 수): 국토부 보도자료와 같은 기준(2026-01~10 합 110,011 일치). 공급 약속 이행(collector/promises.py)
    "starts_sudo_all": Series("DT_MLTM_5387", "13103766969T1", (f"{_A}.0002", "13102766969B.0001", "13102766969C.0001", "13102766969D.0001"), "116"),
    # 주택유형별 주택건설 인허가실적(월별 누계) > 아파트, 호. 2007 부터
    "permits_sudo": Series("DT_MLTM_1948", "13103871090T1", (f"{_PA}.0002", _PB, _PC, _PD), "116", year_to_date=True),
    "permits_seoul": Series("DT_MLTM_1948", "13103871090T1", (f"{_PA}.0003", _PB, _PC, _PD), "116", year_to_date=True),
    # F3 (📖 p.155~160) 시·군·구별 미분양현황 > 시도 계, 호. 2000 부터
    "unsold_seoul": Series("DT_MLTM_2082", "13103871087T1", ("13102871087A.0002", "13102871087B.0001"), "116"),
    "unsold_incheon": Series("DT_MLTM_2082", "13103871087T1", ("13102871087A.0005", "13102871087B.0001"), "116"),
    "unsold_gyeonggi": Series("DT_MLTM_2082", "13103871087T1", ("13102871087A.0009", "13102871087B.0001"), "116"),
    # 공사완료후(준공 후) 미분양현황 > 시도 > 계·계·계, 호. 2007 부터
    "unsold_done_seoul": Series("DT_MLTM_5328", "13103871088T1", ("13102871088A.0002", "13102871088B.0002", "13102871088C.0001", "13102871088D.0001"), "116"),
    "unsold_done_incheon": Series("DT_MLTM_5328", "13103871088T1", ("13102871088A.0006", "13102871088B.0002", "13102871088C.0001", "13102871088D.0001"), "116"),
    "unsold_done_gyeonggi": Series("DT_MLTM_5328", "13103871088T1", ("13102871088A.0010", "13102871088B.0002", "13102871088C.0001", "13102871088D.0001"), "116"),
}


# 2026-12-26: KOSIS 가 이틀(12-24·25) 응답이 없어 항목마다 5분 30초(60초 × 5번)씩 기다리다 rone 작업이 2시간 제한에 끊기고 뒤 단계(KB·갈아타기 후보)가 못 돎
#   → 한 항목이 다섯 번 다 끊기면 다음 항목은 한 번만 물어보고, 그것도 끊기면 이번 실행에서는 더 부르지 않는다. 한 번이라도 받으면 처음으로
DOWN_AFTER = 2
_lost = 0   # 이어서 끝까지 끊긴 항목 수(프로세스 안에서만)


def _call(params: dict, retries: int = 5) -> list | dict:
    global _lost
    if _lost >= DOWN_AFTER:
        raise ApiError("KOSIS 응답 없음 → 이번 실행은 건너뜀")
    if _lost:
        retries = 1
    q = urllib.parse.urlencode({"method": "getList", "apiKey": os.environ["KOSIS_API_KEY"], "format": "json", "jsonVD": "Y", **params})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(URL + "?" + q, timeout=60) as r:
                got = json.loads(r.read())
            _lost = 0
            return got
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise QuotaExceeded("HTTP 429") from None
            raise ApiError(f"HTTP {e.code}") from None
        # 2026-11-21: 응답이 중간에 끊긴 것(http.client.IncompleteRead)은 재시도 대상에 없어 rone 작업 전체가 실패했다 → HTTPException 도 재시도
        except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError, json.JSONDecodeError):
            if attempt == retries - 1:
                _lost += 1
                raise ApiError("connection failed") from None
            time.sleep(2 * 2**attempt)
    raise AssertionError("unreachable")


def parse(j: list | dict) -> list[tuple[str, float]]:
    """응답 → [(YYYYMM, 값)] 오래된 것부터. 데이터 없음(err 30)은 빈 목록, 그 밖의 오류는 ApiError."""
    if isinstance(j, dict):
        if str(j.get("err")) == "30":
            return []
        raise ApiError(f"KOSIS err {j.get('err')} {j.get('errMsg')}")
    return sorted((r["PRD_DE"], float(r["DT"])) for r in j if r.get("DT") not in (None, "", "-"))


def from_year_to_date(pts: list[tuple[str, float]]) -> list[tuple[str, float]]:
    """월별 누계 → 달별 값. 1월은 그대로, 이후 달은 전달 누계와의 차. 전달이 빠지면 그 달은 버린다."""
    d = dict(pts)
    out = []
    for p, v in pts:
        if p.endswith("01"):
            out.append((p, v))
        else:
            prev = f"{p[:4]}{int(p[4:]) - 1:02d}"
            if prev in d:
                out.append((p, v - d[prev]))
    return out


def fetch(name: str, start: str, end: str) -> list[tuple[str, float]]:
    s = SERIES[name]
    objs = {f"objL{i + 1}": o for i, o in enumerate(s.objs)}
    pts = parse(_call({"orgId": s.org_id, "tblId": s.tbl_id, "itmId": s.itm_id, **objs,
                       "prdSe": "M", "startPrdDe": start, "endPrdDe": end}))
    return from_year_to_date(pts) if s.year_to_date else pts


# F3 시군구별 미분양 (📖 원인 5가지 p.155~160). C1 = 시도, C2 = 시군구(경기는 시 단위, 인천은 2026-07 개편 뒤 구 이름).
# 2026-10-18 실제 응답으로 확인: 서울 25구, 인천 11곳, 경기 31시군
UNSOLD_SIDO = {"서울": ("13102871087A.0002", "13102871088A.0002"), "인천": ("13102871087A.0005", "13102871088A.0006"),
               "경기": ("13102871087A.0009", "13102871088A.0010")}


def fetch_unsold_sgg(start: str, end: str) -> list[dict]:
    """[{period, sido, name, unsold, unsold_done}] 시도 '계' 행은 뺀다. 준공 후 값이 없는 시군구는 None."""
    out: dict[tuple[str, str, str], dict] = {}
    for sido, (a_all, a_done) in UNSOLD_SIDO.items():
        for r in _rows(_call({"orgId": "116", "tblId": "DT_MLTM_2082", "itmId": "13103871087T1", "objL1": a_all, "objL2": "ALL",
                              "prdSe": "M", "startPrdDe": start, "endPrdDe": end})):
            if r["C2_NM"] != "계":
                out[(r["PRD_DE"], sido, r["C2_NM"])] = dict(period=r["PRD_DE"], sido=sido, name=r["C2_NM"], unsold=int(float(r["DT"])), unsold_done=None)
        for r in _rows(_call({"orgId": "116", "tblId": "DT_MLTM_5328", "itmId": "13103871088T1", "objL1": a_done, "objL2": "ALL",
                              "objL3": "13102871088C.0001", "objL4": "13102871088D.0001", "prdSe": "M", "startPrdDe": start, "endPrdDe": end})):
            k = (r["PRD_DE"], sido, r["C2_NM"])
            if r["C2_NM"] != "계" and k in out:
                out[k]["unsold_done"] = int(float(r["DT"]))
    return sorted(out.values(), key=lambda x: (x["period"], x["sido"], x["name"]))


# H6 주민 소득 (관점 D7, 📖 한계 시세 = 그 지역 주민 소득·자산 p.218~219, ▶ D7 0:47): 국세청 시·군·구별 근로소득 연말정산 신고현황(주소지),
# orgId 133 DT_133001N_4215, 연간 2016~ (2026-10-19 확인, 2023년까지). 총급여 = 신고현황 B02 '과세대상근로소득(총급여)', 금액 백만원·인원 명.
# 일하는 곳이 아니라 사는 곳 기준. 경기는 시 단위('수원시'), 인천 '미추홀구(남구)'처럼 옛 이름이 괄호로 붙는다
INCOME_TABLE = "DT_133001N_4215"
INCOME_SIDO = {"A01": "서울", "A02": "인천", "A03": "경기"}


def fetch_income(start: str, end: str) -> list[dict]:
    """[{year, sido, name, persons, pay_mil}] 수도권 시군구만 (시도 합계 행은 뺀다)."""
    out: dict[tuple[str, str], dict] = {}
    for r in _rows(_call({"orgId": "133", "tblId": INCOME_TABLE, "itmId": "ALL", "objL1": "ALL", "objL2": "B02",
                          "prdSe": "Y", "startPrdDe": start, "endPrdDe": end})):
        sido = INCOME_SIDO.get(r["C1"][:3])
        if not sido or len(r["C1"]) == 3:
            continue
        name = re.sub(r"\(.*?\)", "", r["C1_NM"]).strip()
        g = out.setdefault((r["PRD_DE"], r["C1"]), dict(year=r["PRD_DE"], sido=sido, name=name, persons=None, pay_mil=None))
        g["persons" if r["ITM_ID"] == "T001" else "pay_mil"] = int(float(r["DT"]))
    return sorted((x for x in out.values() if x["persons"] and x["pay_mil"] is not None), key=lambda x: (x["year"], x["sido"], x["name"]))


def _rows(j: list | dict) -> list[dict]:
    if isinstance(j, dict):
        if str(j.get("err")) == "30":
            return []
        raise ApiError(f"KOSIS err {j.get('err')} {j.get('errMsg')}")
    return [r for r in j if r.get("DT") not in (None, "", "-")]


def sgg_codes(sido: str, name: str, regions: dict[str, str]) -> list[str]:
    """KOSIS 시군구 이름 → 우리 시군구 코드들. 경기 '수원시' → 수원시 4개 구. 못 찾으면 []."""
    pre = f"{sido} {name}"
    return sorted(c for c, n in regions.items() if n == pre or n.startswith(pre + " "))


# H3 학령인구·D7 생산가능인구: 주민등록인구 시군구 × 5세 구간, 월별 (orgId 101 DT_1B04005N, 2026-10-18 확인).
# objL1 은 우리 시군구 코드와 같다(인천·화성 새 구 코드도 됨, 개편 뒤 달만).
POP_TABLE = "DT_1B04005N"


def age_lo(label: str) -> int | None:
    """'5 - 9세' → 5, '100+' → 100, '계' → None."""
    s = label.replace(" ", "")
    if s.endswith("+"):
        return int(s[:-1])
    if "-" in s:
        return int(s.split("-")[0])
    return None


def fetch_population(code: str, start: str, end: str) -> dict[str, dict[str, int]]:
    """{YYYYMM: {total, school(5~19세), working(15~64세), old(65세+)}}"""
    out: dict[str, dict[str, int]] = {}
    for r in _rows(_call({"orgId": "101", "tblId": POP_TABLE, "itmId": "T2", "objL1": code, "objL2": "ALL",
                          "prdSe": "M", "startPrdDe": start, "endPrdDe": end})):
        g = out.setdefault(r["PRD_DE"], {"total": 0, "school": 0, "working": 0, "old": 0})
        v, lo = int(float(r["DT"])), age_lo(r["C2_NM"])
        if lo is None:
            g["total"] = v
        else:
            g["school"] += v if 5 <= lo < 20 else 0
            g["working"] += v if 15 <= lo < 65 else 0
            g["old"] += v if lo >= 65 else 0
    return out
