"""국토교통부 아파트 매매 실거래가 상세 자료 (공공데이터포털).

호출: GET https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev
      serviceKey, LAWD_CD(시군구 5자리), DEAL_YMD(계약월 YYYYMM), numOfRows, pageNo
응답 필드는 2026-10-11 실제 응답(서울 강남구 2026-08, 98건)으로 확인했다.
  - aptSeq        단지일련번호 (예: 11680-279). 법정동코드 5자리-일련번호
  - dealAmount    "312,000" (만원, 쉼표 포함)
  - cdealType     'O' 이면 계약 해제, 아니면 공백. cdealDay 는 해제 사유 발생일 "YY.MM.DD"
  - dealingGbn    '중개거래' | '직거래'
  - rgstDate      등기일 "YY.MM.DD" (신고일이 아니다. 등기 전이면 공백). 등록일(first_seen_date) 대용으로 쓰지 않는다
거래 고유 ID가 없어 deal_key 를 직접 만든다 (docs/ARCHITECTURE.md 4.1).

한계: 1페이지 numOfRows=1000 호출은 이 환경의 프록시에서 터널이 끊겼다. 100건씩 받는다.
서비스키는 환경 변수 DATA_GO_KR_SERVICE_KEY 에서만 읽고 출력·로그에 남기지 않는다.
"""

from __future__ import annotations

import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date

TRADE_URL = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"
RENT_URL = "https://apis.data.go.kr/1613000/RTMSDataSvcAptRent/getRTMSDataSvcAptRent"
# 분양권·입주권 전매 (2026-10-21 사용자 활용신청 뒤 확인). 신축·재건축은 등기 전까지 매매 자료에 안 나오고 여기로만 신고된다
RIGHT_URL = "https://apis.data.go.kr/1613000/RTMSDataSvcSilvTrade/getRTMSDataSvcSilvTrade"
# 이 환경(클라우드 세션)에서는 1000건 요청 시 터널이 끊겨 100 이 기본. Actions 에서는 HC_PAGE_SIZE=1000 을 시도한다(미검증).
PAGE_SIZE = int(os.environ.get("HC_PAGE_SIZE", "100"))


@dataclass(frozen=True)
class Deal:
    apt_seq: str
    apt_name: str
    region_code: str  # sggCd
    umd_name: str
    build_year: int | None
    contract_date: date
    area_m2: float
    floor: int
    price_10k: int
    deal_type: str  # '중개' | '직거래'
    is_cancelled: bool
    cancel_date: date | None
    rgst_date: date | None
    # 단지 식별용 (K-apt 연결, collector/kapt.py). 2026-10-12 실제 응답으로 확인
    bjd_code: str = ""      # 법정동 10자리 = sggCd + umdCd
    jibun: str = ""         # '316', '12-3'
    road_addr: str = ""     # '삼성로 212' (roadNm + roadNmBonbun-roadNmBubun)
    apt_dong: str = ""      # 동(aptDong). 등기된 거래만 채워진다(2026-08 강남 샘플: 등기 3건 중 2건 '101'·'이'). 2026-12-06

    @property
    def area_group(self) -> int:
        return int(self.area_m2)  # 84.91 → 84 (docs 4.3)

    @property
    def deal_key(self) -> str:
        return f"{self.apt_seq}|{self.contract_date.isoformat()}|{self.area_m2:g}|{self.floor}|{self.price_10k}"


@dataclass(frozen=True)
class RightDeal:
    """분양권·입주권 거래 1건. 2026-10-21 실제 응답(강동구 2025-06~2026-10)으로 확인.

    - aptNm 표기가 같은 단지도 달라진다('더샵 강동센트럴시티' / '더샵강동센트럴시티'), jibun 도 바뀐다(410-100 → 585). aptSeq 없음
    - ownershipGbn '입' = 입주권(재건축·재개발 조합원 권리), 그 밖(공백 등) = 분양권으로 둔다
    - 입주권 가격은 추가분담금이 빠진 권리가라 같은 평형 새 아파트 값보다 낮게 보일 수 있다
    """

    region_code: str
    apt_name: str
    umd_name: str
    jibun: str
    contract_date: date
    area_m2: float
    floor: int | None
    price_10k: int
    kind: str          # '입주권' | '분양권'
    deal_type: str     # '중개' | '직거래'
    is_cancelled: bool
    cancel_date: date | None

    @property
    def area_group(self) -> int:
        return int(self.area_m2)

    @property
    def base_key(self) -> str:
        return f"{self.region_code}|{self.apt_name.replace(' ', '')}|{self.contract_date.isoformat()}|{self.area_m2:g}|{self.floor}|{self.price_10k}"


def _item_to_right(item: ET.Element) -> RightDeal:
    cancelled = _t(item, "cdealType") == "O"
    return RightDeal(
        region_code=_t(item, "sggCd"), apt_name=_t(item, "aptNm"), umd_name=_t(item, "umdNm"), jibun=_t(item, "jibun"),
        contract_date=date(int(_t(item, "dealYear")), int(_t(item, "dealMonth")), int(_t(item, "dealDay"))),
        area_m2=float(_t(item, "excluUseAr")), floor=int(_t(item, "floor")) if _t(item, "floor").lstrip("-").isdigit() else None,
        price_10k=int(_t(item, "dealAmount").replace(",", "")), kind="입주권" if _t(item, "ownershipGbn") == "입" else "분양권",
        deal_type="직거래" if _t(item, "dealingGbn") == "직거래" else "중개",
        is_cancelled=cancelled, cancel_date=_yy_mm_dd(_t(item, "cdealDay")) if cancelled else None,
    )


def parse_right_page(xml_text: str) -> tuple[list[RightDeal], int]:
    return _parse_page(xml_text, _item_to_right)


def fetch_rights(lawd_cd: str, deal_ymd: str, service_key: str | None = None) -> list[RightDeal]:
    """시군구 1곳·계약월 1개의 분양권·입주권 거래 전체 (해제 포함)."""
    return _fetch_all(RIGHT_URL, parse_right_page, lawd_cd, deal_ymd, service_key)


@dataclass(frozen=True)
class Rent:
    """전월세 1건. 2026-10-11 실제 응답(강남 2026-09, 1,119건 중 100건)으로 필드 확인.

    - deposit / monthlyRent : 만원, 쉼표 포함. monthlyRent '0' 이면 전세
    - contractType          : '신규' | '갱신' | '' (공백 14%)
    - useRRRight            : '사용' 이면 갱신요구권 사용, 아니면 공백
    - contractTerm          : '26.10~28.10' (계약기간, 공백 가능)
    - preDeposit / preMonthlyRent : 종전 계약 (갱신일 때)
    해제 필드는 없다.
    """

    apt_seq: str
    apt_name: str
    region_code: str
    contract_date: date
    area_m2: float
    floor: int | None
    deposit_10k: int
    monthly_rent_10k: int
    contract_type: str | None  # '신규' | '갱신' | None
    used_renewal_right: bool
    contract_term: str | None  # 원문
    term_start: date | None  # 계약기간 시작 월 1일
    term_end: date | None
    pre_deposit_10k: int | None
    pre_monthly_rent_10k: int | None
    is_cancelled: bool = False  # 스냅샷 비교 공용 (전월세는 해제 개념 없음)

    @property
    def deal_key(self) -> str:
        return (f"{self.apt_seq}|{self.contract_date.isoformat()}|{self.area_m2:g}|{self.floor}|"
                f"{self.deposit_10k}|{self.monthly_rent_10k}")


class ApiError(RuntimeError):
    pass


class ConnFailed(ApiError):
    """이번 호출만 (재시도 5회 끝에) 연결하지 못함. 짧은 끊김일 수 있어 그 지역만 건너뛰어도 된다. 연달아면 Unreachable."""


class QuotaExceeded(ApiError):
    """일일 호출 한도 초과(또는 HTTP 429). 재시도하지 않고 작업 전체를 멈춘다."""


class Unreachable(QuotaExceeded):
    """공공데이터포털에 호출 몇 번이 연달아(각각 재시도 5회 끝에) 접속하지 못함 → 한도 초과처럼 작업 전체를 멈춘다.
    2026-10-12 GitHub 러너에서 apis.data.go.kr 연결이 모두 끊겨 kapt 작업이 호출마다 3분씩 몇 시간을 허비했다.
    다음 실행이 이어서 하므로 멈추는 편이 낫다. 우회(다른 IP 등)는 하지 않는다."""


def stop_why(e: BaseException) -> str:
    """멈춘 이유 (로그 문구용, 뒤에 '로 중단'이 붙는다). 접속 못 한 것을 한도 초과로 적지 않는다."""
    return "공공데이터포털 접속 불가" if isinstance(e, Unreachable) else "호출 한도 초과"


UNREACHABLE_AFTER = int(os.environ.get("HC_UNREACHABLE_AFTER", "3"))
# 2026-10-14: 끊김은 대개 짧게 몰려 온다(같은 API 를 번갈아 부르면 끊김 2~5번 뒤 다시 정상). 바로 멈추지 않고
# 1분 → 5분 → 15분 쉬고 같은 호출을 다시 한다. 그래도 안 되면 Unreachable 로 멈춘다(다음 실행이 이어서). 우회는 하지 않는다
CONN_PAUSES = (60, 300, 900)
_conn_fails = 0
_pause_i = 0
# 2026-12-19: 12-18 아침 apis.data.go.kr 가 80분 넘게 응답 없음(08:56~10:18 KST 내내 시간 초과). 수집 단계가 22분 쉬고 멈춘 뒤
# 다음 단계(전월세 재확인)가 같은 22분을 또 기다렸다. 같은 작업에서 앞 단계가 접속 못 하고 멈췄으면 이 파일을 남기고,
# 뒤 단계는 쉬지 않고 한 번만 확인한 뒤 멈춘다(그사이 살아났으면 지우고 평소대로). 경로는 워크플로가 HC_DOWN_FILE 로 준다
DOWN_ENV = "HC_DOWN_FILE"


def _down_file() -> str:
    return os.environ.get(DOWN_ENV, "")


def mark_seen(why: str = "") -> None:
    """이 작업에서 접속 불가를 겪었다고 남긴다(HC_DOWN_SEEN). 뒤 단계가 성공해도 지우지 않는다 → 워크플로 마지막 단계가 1시간 뒤 다시 받기를 부른다(2027-01-01)."""
    f = os.environ.get("HC_DOWN_SEEN", "")
    if f:
        with open(f, "w") as fh:
            fh.write(why or "connection failed")


def _down_before() -> bool:
    f = _down_file()
    return bool(f) and os.path.exists(f)


def note_ok() -> None:
    global _conn_fails, _pause_i
    _conn_fails = 0
    _pause_i = 0
    if _down_before():
        os.remove(_down_file())


def conn_why(e: BaseException) -> str:
    """연결 실패 종류(시간 초과·거부·주소 못 찾음 등). 원인을 가리려고 남긴다. URL(키 포함)은 싣지 않는다."""
    r = getattr(e, "reason", None)
    return type(r if isinstance(r, BaseException) else e).__name__


def conn_pause() -> bool:
    """재시도를 다 쓴 연결 실패가 이번으로 UNREACHABLE_AFTER 번째면, 남은 휴식이 있을 때 쉬고 True(같은 호출을 다시 하라)."""
    global _conn_fails, _pause_i
    if _down_before():
        return False
    if _conn_fails + 1 >= UNREACHABLE_AFTER and _pause_i < len(CONN_PAUSES):
        print(f"  공공데이터포털 연결 실패 {_conn_fails + 1}번 연속 → {CONN_PAUSES[_pause_i]}초 쉬고 다시", file=sys.stderr, flush=True)
        time.sleep(CONN_PAUSES[_pause_i])
        _pause_i += 1
        _conn_fails = UNREACHABLE_AFTER - 1   # 쉬고 나서도 실패하면 바로 다음 휴식(또는 멈춤)
        return True
    return False


def conn_failed(why: str = "") -> ApiError:
    """재시도를 다 쓴 연결 실패 1회를 세고, 연달아 UNREACHABLE_AFTER 번이면 Unreachable 을 돌려준다 (호출한 쪽이 raise)."""
    global _conn_fails
    _conn_fails += 1
    w = f" ({why})" if why else ""
    if _down_before():
        return Unreachable(f"connection failed{w}, 앞 단계도 접속 못 함")
    if _conn_fails >= UNREACHABLE_AFTER:
        mark_seen(why)
        if _down_file():
            with open(_down_file(), "w") as fh:
                fh.write(why or "connection failed")
        return Unreachable(f"connection failed {_conn_fails} calls in a row{w}")
    return ConnFailed(f"connection failed{w}")


def _t(item: ET.Element, tag: str) -> str:
    return (item.findtext(tag) or "").strip()


def _yy_mm_dd(s: str) -> date | None:
    if not s:
        return None
    yy, mm, dd = s.split(".")
    return date(2000 + int(yy), int(mm), int(dd))


def _money(s: str) -> int | None:
    s = s.replace(",", "").strip()
    return int(s) if s else None


def _term(s: str) -> tuple[date | None, date | None]:
    """'26.10~28.10' → (2026-10-01, 2028-10-01). 형식이 다르면 (None, None)."""
    try:
        a, b = s.split("~")
        (ya, ma), (yb, mb) = a.split("."), b.split(".")
        return date(2000 + int(ya), int(ma), 1), date(2000 + int(yb), int(mb), 1)
    except ValueError:
        return None, None


def _item_to_rent(item: ET.Element) -> Rent:
    term = _t(item, "contractTerm")
    start, end = _term(term) if term else (None, None)
    ctype = _t(item, "contractType")
    return Rent(
        apt_seq=_t(item, "aptSeq"),
        apt_name=_t(item, "aptNm"),
        region_code=_t(item, "sggCd"),
        contract_date=date(int(_t(item, "dealYear")), int(_t(item, "dealMonth")), int(_t(item, "dealDay"))),
        area_m2=float(_t(item, "excluUseAr")),
        floor=int(_t(item, "floor")) if _t(item, "floor") else None,
        deposit_10k=_money(_t(item, "deposit")) or 0,
        monthly_rent_10k=_money(_t(item, "monthlyRent")) or 0,
        contract_type=ctype if ctype in ("신규", "갱신") else None,
        used_renewal_right=_t(item, "useRRRight") == "사용",
        contract_term=term or None,
        term_start=start,
        term_end=end,
        pre_deposit_10k=_money(_t(item, "preDeposit")),
        pre_monthly_rent_10k=_money(_t(item, "preMonthlyRent")),
    )


def _item_to_deal(item: ET.Element) -> Deal:
    cancelled = _t(item, "cdealType") == "O"
    return Deal(
        apt_seq=_t(item, "aptSeq"),
        apt_name=_t(item, "aptNm"),
        region_code=_t(item, "sggCd"),
        umd_name=_t(item, "umdNm"),
        build_year=int(_t(item, "buildYear")) if _t(item, "buildYear") else None,
        contract_date=date(int(_t(item, "dealYear")), int(_t(item, "dealMonth")), int(_t(item, "dealDay"))),
        area_m2=float(_t(item, "excluUseAr")),
        floor=int(_t(item, "floor")),
        price_10k=int(_t(item, "dealAmount").replace(",", "")),
        deal_type="직거래" if _t(item, "dealingGbn") == "직거래" else "중개",
        is_cancelled=cancelled,
        cancel_date=_yy_mm_dd(_t(item, "cdealDay")) if cancelled else None,
        rgst_date=_yy_mm_dd(_t(item, "rgstDate")),
        bjd_code=_t(item, "sggCd") + _t(item, "umdCd"),
        jibun=_t(item, "jibun"),
        road_addr=_road(_t(item, "roadNm"), _t(item, "roadNmBonbun"), _t(item, "roadNmBubun")),
        apt_dong=_t(item, "aptDong"),
    )


def _road(name: str, bon: str, bu: str) -> str:
    """'삼성로', '00212', '00000' → '삼성로 212'. 번호가 없으면 ''."""
    if not name or not bon.strip("0"):
        return ""
    return f"{name} {int(bon)}" + (f"-{int(bu)}" if bu.strip("0") else "")


_QUOTA_MARKERS = ("LIMITED_NUMBER_OF_SERVICE_REQUESTS", "EXCEEDS")


def _parse_page(xml_text: str, conv):
    """한 페이지 XML → (목록, totalCount). 오류 응답이면 ApiError, 한도 초과면 QuotaExceeded."""
    root = ET.fromstring(xml_text)
    code = root.findtext("header/resultCode")
    if root.tag == "OpenAPI_ServiceResponse":  # 게이트웨이 오류 형식
        msg = root.findtext(".//returnAuthMsg") or "gateway error"
        reason = root.findtext(".//returnReasonCode") or ""
        if reason == "22" or any(m in msg for m in _QUOTA_MARKERS):
            raise QuotaExceeded(msg)
        raise ApiError(msg)
    if code is not None and code != "000":
        msg = f"resultCode={code} {root.findtext('header/resultMsg')}"
        if code == "22" or any(m in msg for m in _QUOTA_MARKERS):
            raise QuotaExceeded(msg)
        raise ApiError(msg)
    body = root.find("body")
    total = int(body.findtext("totalCount") or 0)
    return [conv(i) for i in body.findall("items/item")], total


def parse_trade_page(xml_text: str) -> tuple[list[Deal], int]:
    return _parse_page(xml_text, _item_to_deal)


def parse_rent_page(xml_text: str) -> tuple[list[Rent], int]:
    return _parse_page(xml_text, _item_to_rent)


SERVER_RETRY = (5, 15)   # 5xx 재시도 전 쉬는 초(2026-12-08: HTTP 500 이 18칸 → 다시 부르면 바로 받아짐)


def _get(url: str, params: dict[str, str | int], retries: int = 5) -> str:
    """429·403 은 재시도하지 않고 멈춘다. 연결 오류는 짧게, 서버 오류(5xx)는 두 번까지 쉬었다 다시."""
    full = url + "?" + urllib.parse.urlencode(params)
    srv = 0
    why = ""
    while True:
        for attempt in range(retries):
            try:
                with urllib.request.urlopen(full, timeout=30) as r:
                    body = r.read().decode("utf-8")
                note_ok()
                return body
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    raise QuotaExceeded("HTTP 429") from None
                if 500 <= e.code < 600 and srv < len(SERVER_RETRY):
                    time.sleep(SERVER_RETRY[srv])
                    srv += 1
                    continue
                raise ApiError(f"HTTP {e.code}") from None  # URL(키 포함)을 예외에 싣지 않는다
            except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
                why = conn_why(e)
                if attempt < retries - 1:
                    time.sleep(2 * 2**attempt)
        if not conn_pause():
            raise conn_failed(why)


def _fetch_all(url: str, parse, lawd_cd: str, deal_ymd: str, service_key: str | None) -> list:
    key = service_key or os.environ["DATA_GO_KR_SERVICE_KEY"]
    out: list = []
    page = 1
    while True:
        xml_text = _get(
            url, {"serviceKey": key, "LAWD_CD": lawd_cd, "DEAL_YMD": deal_ymd, "numOfRows": PAGE_SIZE, "pageNo": page}
        )
        rows, total = parse(xml_text)
        out.extend(rows)
        if len(out) >= total or not rows:
            return out
        page += 1


def fetch_trades(lawd_cd: str, deal_ymd: str, service_key: str | None = None) -> list[Deal]:
    """시군구 1곳·계약월 1개의 매매 전체 (해제 포함)."""
    return _fetch_all(TRADE_URL, parse_trade_page, lawd_cd, deal_ymd, service_key)


def fetch_rents(lawd_cd: str, deal_ymd: str, service_key: str | None = None) -> list[Rent]:
    """시군구 1곳·계약월 1개의 전월세 전체."""
    return _fetch_all(RENT_URL, parse_rent_page, lawd_cd, deal_ymd, service_key)
