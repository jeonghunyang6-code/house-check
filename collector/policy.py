"""규제 이력: 토지거래허가구역(토허)·규제지역(조정대상지역·투기과열지구)·대출 규제·세금 (0043, jobs/policy.py).

📖 토허제는 거래를 줄여 상승 속도를 늦추지만 가격을 떨어뜨리진 않는다 p.269~270 / 풍선효과 p.288~292 / 지정 여부로 우열을 판단하지 마라 p.270.
쓰임: 차트 사건 표시, C4 거래 유지율 해석(토허 구역은 상승기 거래가 눌림), 풍선효과(규제 경계 안팎 비교).

- ZONES: 출처로 날짜·범위를 확인한 기간만. end=None 은 지금도 유효(2026-10-18 기준). start=None 은 2020년 이전부터
  scope: 'sgg' 시군구 전체(토허는 아파트) / 'dong' 법정동 전체 / 'part' 구역이 그 동의 일부만(단지가 들어가는지 따로 확인)
- EVENTS: 차트 표시용. 2020·2022 경기·인천 규제지역처럼 기사마다 목록이 달라 기간으로 못 넣은 것도 여기에는 있다
날짜는 2026-10-18 웹 검색으로 기사 확인(관보·고시 원문은 못 봄).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

SEOUL = ("11110", "11140", "11170", "11200", "11215", "11230", "11260", "11290", "11305", "11320", "11350", "11380", "11410",
         "11440", "11470", "11500", "11530", "11545", "11560", "11590", "11620", "11650", "11680", "11710", "11740")
GANGNAM4 = ("11680", "11650", "11710", "11170")   # 강남·서초·송파·용산
SEOUL21 = tuple(c for c in SEOUL if c not in GANGNAM4)
GG12 = ("41290", "41210", "41135", "41131", "41133", "41117", "41111", "41115", "41173", "41465", "41430", "41450")
DTN3 = ("41463", "41597", "41310")   # 용인 기흥구·화성 동탄구·구리시 (2026-06-30 지정)
GG_KEPT = ("41290", "41135", "41131", "41450", "41210")   # 2022-11-14 해제 때 남은 경기 4곳(과천·성남 분당·수정·하남·광명)

S_2020_JAMSAM = "https://kbthink.com/main/real-estate/real-estate-issue/our-house-issues/our-house-issues-230515.html"
S_2021_FOUR = "https://biz.sbs.co.kr/amp/article/20000012899"
S_2025_02 = "https://www.newsis.com/view/NISX20250212_0003063014"
S_2025_03 = "https://v.daum.net/v/20250319110519206"
S_2025_10_TOH = "https://gangdong.go.kr/web/newportal/press/14703"
S_2025_10_REG = "https://biz.sbs.co.kr/amp/article/20000266053"
S_2023_01 = "https://www.newsis.com/view/NISX20230103_0002146372"
S_2022_11 = "https://www.mt.co.kr/estate/2022/11/10/2022111006405372658"
S_2020_06 = "https://www.dailian.co.kr/news/view/898248/"
S_2026_09 = "https://news.bizwatch.co.kr/article/real_estate/2026/09/17/0033"
S_2026_06_DTN = "https://gnews.gg.go.kr/briefing/brief_gongbo_view.do?BS_CODE=S017&number=70759"
S_2026_06_REG = "https://www.khan.co.kr/article/202606300805001"
S_2026_05_TAX = "https://www.korea.kr/news/policyNewsView.do?newsId=148959488"
S_2026_05_TOH = "https://m.seoul.co.kr/news/2026/05/12/20260512500087"
S_2026_07_TAX = "https://www.fnnews.com/news/202607311725013083"
S_2025_09_GN = "https://www.ytn.co.kr/_ln/0115_202509171550413887"
S_2026_09_TOH = "https://www.yna.co.kr/view/AKR20260917076651003"
S_2026_10_TAX = "https://www.newsis.com/view/NISX20260929_0003806407"
S_2026_12_TAX = "https://www.fnnews.com/news/202612022137260119"
S_2026_11_GONGSI = "https://www.sedaily.com/article/20118722"          # 2027년 부동산 가격공시 추진방안(11-20 의결): 공동주택 4-30 결정·공시
S_TAX_DAY = "https://www.newsway.co.kr/news/view?ud=2026031609522279388"    # 보유세 과세기준일 6월 1일
S_2025_09_SUP = "https://www.newsis.com/view/NISX20250907_0003318994"
S_2026_01_SUP = "https://www.newsis.com/view/NISX20260129_0003494564"
S_2026_08_SUP = "https://www.yna.co.kr/view/AKR20260813039100003"
S_2026_10_SUP = "https://www.kukinews.com/article/view/kuk202610290074"


@dataclass(frozen=True)
class Zone:
    kind: str                     # '토허' | '규제지역'
    region_codes: tuple[str, ...]
    umd_names: tuple[str, ...] | None   # None = 시군구 전체
    start: date | None
    end: date | None              # 마지막 유효일
    scope: str                    # 'sgg' | 'dong' | 'part'
    note: str
    source: str


ZONES: tuple[Zone, ...] = (
    Zone("토허", ("11680",), ("삼성동", "청담동", "대치동"), date(2020, 6, 23), date(2025, 2, 12), "dong",
         "국제교류복합지구 인근. 2025-02-13 아파트 305곳 중 291곳 해제(은마 등 재건축 14곳은 유지)", S_2020_JAMSAM),
    Zone("토허", ("11710",), ("잠실동",), date(2020, 6, 23), date(2025, 2, 12), "dong",
         "국제교류복합지구 인근. 2025-02-13 대부분 해제(잠실주공5단지 등 재건축은 유지)", S_2020_JAMSAM),
    Zone("토허", ("11680",), ("압구정동",), date(2021, 4, 27), None, "part", "압구정 아파트지구", S_2021_FOUR),
    Zone("토허", ("11560",), ("여의도동",), date(2021, 4, 27), None, "part", "여의도 아파트지구와 인근", S_2021_FOUR),
    Zone("토허", ("11470",), ("목동", "신정동"), date(2021, 4, 27), None, "part", "목동 택지개발지구(걸친 동은 확인 필요)", S_2021_FOUR),
    Zone("토허", ("11200",), ("성수동1가", "성수동2가"), date(2021, 4, 27), None, "part", "성수 전략정비구역(걸친 동은 확인 필요)", S_2021_FOUR),
    Zone("토허", GANGNAM4, None, date(2025, 3, 24), None, "sgg", "강남3구·용산 아파트 전체(약 2,200단지). 2026-12-31 까지로 연장 보도", S_2025_03),
    Zone("토허", SEOUL + GG12, None, date(2025, 10, 20), None, "sgg",
         "10·15 대책, 서울 전역·경기 12곳 아파트. 고시 기간 2026-12-31 → 2027-06-30 까지 6개월 연장(2026-12-18 국토부 발표)", S_2025_10_TOH),
    Zone("규제지역", SEOUL21, None, None, date(2023, 1, 4), "sgg", "조정대상지역·투기과열지구. 2023-01-05 해제", S_2023_01),
    Zone("규제지역", GANGNAM4, None, None, None, "sgg", "2023-01-05 해제 때도 남음", S_2023_01),
    Zone("규제지역", GG_KEPT, None, None, date(2023, 1, 4), "sgg",
         "과천·성남 분당·수정·하남·광명. 시작일은 2020년 이전 또는 2020-06-19(지역마다 다름, 확인 못 함)", S_2023_01),
    Zone("규제지역", SEOUL21 + GG12, None, date(2025, 10, 16), None, "sgg", "10·15 대책, 서울 전역·경기 12곳 조정대상지역·투기과열지구",
         S_2025_10_REG),
    # 2026-10-20 추가(사용자 질문으로 빠진 것 확인). 경기도 공고: 기흥구 81.64㎢·동탄구 55.52㎢·구리시 33.34㎢, 아파트만
    Zone("규제지역", DTN3, None, date(2026, 7, 1), None, "sgg", "용인 기흥·화성 동탄·구리 조정대상지역·투기과열지구(2026-06-30 발표, 7-01 효력)", S_2026_06_REG),
    Zone("토허", DTN3, None, date(2026, 7, 5), date(2027, 12, 31), "sgg", "용인 기흥·화성 동탄·구리 아파트 토지거래허가(2026-07-05~2027-12-31)", S_2026_06_DTN),
)

S_LOAN_2019 = "https://www.dailian.co.kr/news/view/853146/"
S_LOAN_2022 = "https://mobile.newsis.com/view/NISX20221110_0002080430"
S_LOAN_DSR3 = "https://fsc.go.kr/eng/pr010101/84620"
S_LOAN_0627 = "https://www.korea.kr/news/policyNewsView.do?newsId=148945077"
S_LOAN_0907 = "https://www.sedaily.com/NewsView/2GXT6LR4Q1"
S_LOAN_1015 = "https://biz.sbs.co.kr/amp/article/20000265270"
S_LOAN_1015_JS = "https://mobile.newsis.com/view/NISX20251015_0003363513"
# 2026-12-12 사용자 '정책 불러오는 구조 점검 → 싹 다 반영': 2026년 대출·취득세 발표 중 빠진 것(웹 검색, 정부 발표 또는 언론사 2곳 이상)
S_2026_04_LOAN = "https://www.dailian.co.kr/news/view/1628317"            # 2026 가계부채 관리방안(4-01)
S_2026_06_DSR = "https://www.fnnews.com/news/202606301437527182"          # 하반기 스트레스 DSR: 수도권 3% 유지
S_2026_07_FSC = "https://www.korea.kr/news/policyNewsView.do?newsId=148970085"   # 금융위 하반기 업무보고(7-15)
S_2026_08_LOAN = "https://www.dailian.co.kr/news/view/1677858"            # 8·13 금융 대책
S_2026_12_RW = "https://www.fnnews.com/news/202612101826114261"           # 고위험 주담대 위험가중치(12-10)
S_2026_12_DSR = "https://www.ebn.co.kr/news/articleView.html?idxno=1735429"   # DSR 소득 산정 세칙 사전예고(12-11 금감원): 1-25 시행 예정
S_2026_12_TOH = "https://www.fnnews.com/news/202612181412196080"          # 서울 전역·경기 12곳 토허 6개월 연장(12-18 국토부)
S_2025_12_FIRST = "https://www.geumcheon.go.kr/portal/contents.do?key=4561"      # 생애최초 취득세 감면(지특법 36조의3) 구청 안내
S_2026_08_LTAX = "https://www.mt.co.kr/policy/2026/08/26/2026082609464888048"    # 2026 지방세제 개편안(8-26)
S_2027_01_JS = "https://www.newsis.com/view/NISX20260813_0003748358"     # 비거주 1주택자 전세대출 제한 2027-01-01 시행: 대상·예외
S_2026_12_DSRH1 = "https://www.newspim.com/news/view/20261224000645"     # 2027년 상반기 스트레스 DSR: 수도권 3% 유지 방침(12-10 가계부채 점검회의)
S_2027_01_LTAX = "https://www.fnnews.com/news/202612291526282758"          # 지방세특례제한법 개정안 본회의 통과(12-29): 40세 미만 생애최초 300만
S_DSR_RATIO = "https://www.newsis.com/view/NISX20251017_0003367170"      # 스트레스 금리 금리 방식별 반영 비율

# 지금 적용되는 주담대 제도 상한 (시안 계산기 loanCap 과 같아야 한다). 생애최초·서민 실수요자 예외, DSR 은 넣지 않는다(은행 확인)
LOAN_RULES = {
    "asof": date(2025, 10, 16),
    "price_caps": ((150000, 60000), (250000, 40000), (None, 20000)),   # (집값 상한 만원, 대출 상한 만원) 수도권·규제지역
    "ltv": {"규제지역": 0.4, "그 밖 수도권": 0.7, "생애최초": 0.7},   # 생애최초는 10·15 뒤에도 규제지역 70% 유지(금융위 설명, 2026-12-11 기사 3곳 확인)
    "source": S_LOAN_1015,
    # 2026-12-12: 화면 계산기 Calc.DSR(template_v2.html)과 같아야 한다(tests/test_policy.py). 은행권 40%, 수도권·규제지역 주담대 스트레스 3.0%p ×
    # 변동 100%·혼합 80%·주기 40%. 2027년 상반기도 유지 방침(2026-12-10 금융당국) 확인, 은행연합회 고시 원문은
    # 못 봄(2026-12-31) → until 뒤는 UPCOMING 이 알림. 신용대출 1억 초과 1.5%p(3단계)
    "dsr": {"limit": 0.4, "stress": 3.0, "ratio": {"var": 1.0, "mix": 0.8, "cyc": 0.4}, "other_stress": 1.5,
            "until": date(2027, 6, 30), "source": S_DSR_RATIO, "source2": S_2026_12_DSRH1},
    # 생애최초 주택 취득세 감면(지방세특례제한법 36조의3): 취득가 12억 이하, 200만 한도, 2028-12-31 취득분까지(2025-12-30 국회 통과·2026-01 시행).
    # 40세 미만 300만은 2027-01-01 취득분부터(12-29 국회 통과), 12억 기준 유지 여부는 법 원문 미확인 → off_young. 해당 여부는 비공개 기록(v2-plan.fy)에만 두고 없으면 200만. 화면 Calc.FIRST_MAX·FIRST_OFF 와 같아야 한다
    "first_tax": {"max_price": 120000, "off": 200, "off_young": 300, "until": date(2028, 12, 31), "source": S_2025_12_FIRST},
}

EVENTS: tuple[tuple[date, str, str, str], ...] = (
    (date(2019, 12, 17), "대출", "12·16 대책: 투기·투기과열지구 15억 초과 아파트 주담대 금지, 9억 초과분 LTV 20%", S_LOAN_2019),
    (date(2022, 12, 1), "대출", "15억 초과 아파트 주담대 허용, 무주택·1주택 LTV 50%(12월 시행, 날짜는 1일로 둠)", S_LOAN_2022),
    (date(2025, 7, 1), "대출", "스트레스 DSR 3단계(수도권·규제지역, 가산금리 1.5%p)", S_LOAN_DSR3),
    (date(2025, 6, 28), "대출", "6·27 대책: 수도권·규제지역 주택구입 주담대 6억 한도, 6개월 안 전입, 생애최초 LTV 70%", S_LOAN_0627),
    (date(2025, 9, 8), "대출", "9·7 대출수요 추가 관리: 규제지역 LTV 50→40%, 수도권·규제지역 1주택자 전세대출 한도 2억, 주택매매·임대사업자 주담대 금지(2026-10-21 정책 감지 시험에서 찾음)", S_LOAN_0907),
    (date(2025, 10, 16), "대출", "10·15 대책: 주담대 한도 15억 이하 6억·25억 이하 4억·초과 2억, 규제지역 LTV 40%, 스트레스 금리 하한 3%", S_LOAN_1015),
    (date(2025, 10, 29), "대출", "1주택자 수도권·규제지역 전세대출 이자 DSR 반영", S_LOAN_1015_JS),
    # 2026-12-12 추가(구조 점검: 뉴스 감지는 2026-10-29부터라 그 전 대출 발표가 빠짐)
    (date(2026, 4, 1), "대출", "2026 가계부채 관리방안: 다주택자 수도권·규제지역 아파트 주담대 만기연장 원칙 불허(4-17 시행), 주담대 별도 관리목표", S_2026_04_LOAN),
    (date(2026, 6, 30), "대출", "하반기 스트레스 DSR: 수도권·규제지역 주담대 스트레스 금리 3.0%·적용비율 100% 연말까지 유지, 지방은 2단계(1.5%·50%) 유지", S_2026_06_DSR),
    (date(2026, 7, 15), "대출", "금융위 하반기 업무보고: DSR 소득 산정 변경(2027-01, 소득 상승률 20% 넘으면 최근 2년·30% 넘으면 3년 평균 — 정부 자료 기준, "
                              "기사마다 기준 표기 다름), 고위험 주담대 은행 자본규제 강화 예고", S_2026_07_FSC),
    (date(2026, 8, 13), "대출", "8·13 금융 대책: 비거주 1주택자 공적 전세대출 보증 제한·1주택자 보증비율 축소(2027-01 시행), LTV·DSR·주담대 한도는 유지, "
                              "비거주 1주택자 주담대 규제는 추후 발표", S_2026_08_LOAN),
    (date(2026, 12, 10), "대출", "고위험 주담대 은행 위험가중치 2~4배(대출 4억 초과이면서 DSR 35% 초과 3배, 25억 초과 집 LTV 40% 초과 4배 등, 2027년 1분기부터, 은행 자본규제), "
                               "수도권·규제지역 주담대 스트레스 금리 3.0% 2027년 상반기도 유지, 지방은 2단계 연장", S_2026_12_RW),
    (date(2026, 12, 11), "대출", "DSR 소득 산정 변경 사전예고: 2027-01-25 시행 예정(소득이 20% 넘게 오르면 2년 평균, 30% 넘으면 2년·3년 평균 중 낮은 금액, "
                               "1-24 까지 매매계약·계약금 납부나 대출 신청을 마치면 종전 기준, 의견 수렴 12-31 까지)", S_2026_12_DSR),
    (date(2027, 1, 1), "대출", "비거주 1주택자 전세대출 제한 시행(8·13 대책): 수도권·규제지역 아파트 1채를 세 주고 본인도 배우자도 산 적이 없으면 전세대출 신규·만기연장 원칙적 금지. "
                             "하루라도 살았거나 부모·자녀에게 세 준 집은 제외, 토허구역에서 세입자 계약이 끝나면 들어가 살 집 등은 예외. "
                             "1주택자 전세보증 비율 80→70%(지방 90→80%), 무주택자는 그대로", S_2027_01_JS),
    (date(2027, 1, 1), "세금", "1월 1일 시행 두 가지. 다주택 양도세 중과 완화(2026-12-02 국회 통과): 조정대상지역에서 2년 이상 가진 집을 팔 때 더 내는 세율이 "
                             "2주택 20 → 5%p, 3주택 이상 30 → 10%p. 2028년은 10·15%p, 2029년부터 원래대로. "
                             "생애최초 취득세 감면 확대(2026-12-29 국회 통과): 40세 미만 한도 200 → 300만, 주거용 오피스텔도 포함. "
                             "계약일이 아니라 취득일(보통 잔금일)이 2027-01-01 이후인 집부터", S_2027_01_LTAX),   # 기본키가 (날짜, 종류)라 한 줄에
    (date(2020, 6, 19), "규제지역", "6·17 대책: 경기·인천 대부분 조정대상지역, 수원·안양·용인 수지 등 경기 10곳·인천 3구 투기과열", S_2020_06),
    (date(2020, 6, 23), "토허", "잠실·삼성·대치·청담 토지거래허가", S_2020_JAMSAM),
    (date(2021, 4, 27), "토허", "압구정·여의도·목동·성수 토지거래허가", S_2021_FOUR),
    (date(2022, 11, 14), "규제지역", "서울·과천·성남 분당·수정·하남·광명 외 규제지역 해제", S_2022_11),
    (date(2023, 1, 5), "규제지역", "강남3구·용산 외 규제지역 해제", S_2023_01),
    (date(2025, 2, 13), "토허", "잠실·삼성·대치·청담 아파트 대부분 토지거래허가 해제", S_2025_02),
    (date(2025, 3, 24), "토허", "강남3구·용산 아파트 전체 토지거래허가", S_2025_03),
    (date(2025, 10, 16), "규제지역", "10·15 대책: 서울 전역·경기 12곳 규제지역", S_2025_10_REG),
    (date(2025, 10, 20), "토허", "서울 전역·경기 12곳 아파트 토지거래허가", S_2025_10_TOH),
    # 2026-10-20 추가(사용자 질문으로 빠진 것 확인, 웹 검색 기사 기준). 세금은 1주택 실수요자 계산에는 안 쓰고 사건 표시만
    (date(2025, 12, 30), "세금", "지방세특례제한법 개정 국회 통과: 생애최초 주택 취득세 감면(12억 이하·200만) 2028년 말 취득분까지 연장, 본인 거주 목적 요건(2026-01 시행)", S_2025_12_FIRST),
    (date(2026, 8, 26), "세금", "2026 지방세제 개편안(행안부): 생애최초 취득세 감면에 주거용 오피스텔 포함, 40세 미만 한도 200 → 300만. 정부안 단계(2026-12-29 국회 통과 → 2027-01-01 시행)", S_2026_08_LTAX),
    (date(2026, 5, 10), "세금", "다주택자 양도세 중과 재시행: 유예 5월 9일 종료(그 전 계약분은 잔금 기한 예외)", S_2026_05_TAX),
    (date(2026, 5, 12), "토허", "토허 구역 실거주 의무 유예를 세입자 있는 주택 전체로 확대: 무주택 매수자, 2026-12-31까지 허가 신청, 늦어도 2028-05-11 입주", S_2026_05_TOH),
    (date(2026, 7, 1), "규제지역", "용인 기흥·화성 동탄·구리 규제지역(6-30 발표)", S_2026_06_REG),
    (date(2026, 7, 5), "토허", "용인 기흥·화성 동탄·구리 아파트 토지거래허가(~2027-12-31)", S_2026_06_DTN),
    (date(2026, 8, 3), "세금", "2026 세제개편안(8·3): 다주택 양도세 중과 한시 완화(2주택 +20→5%p, 3주택 +30→10%p, 2028년 10·15%p), 보유세 강화. 정부안 발표(2026-12-02 국회 통과: 양도세 완화는 그대로, 종부세는 수정). 7-31 은 사전 보도, 정부 발표는 8-03", S_2026_07_TAX),
    # 2026-10-21 추가: 정책 감지 규칙으로 2025-01~2026-10 기사를 훑어 빠진 것(기사 확인)
    (date(2025, 9, 17), "토허", "강남3구·용산 아파트 토허 2026-12-31 까지 1년 3개월 연장(서울시 도시계획위원회)", S_2025_09_GN),
    (date(2026, 9, 17), "토허", "토허 실거주 의무 유예(세입자 있는 주택) 신청 기한 2027년 말까지 연장, 유예 인정 기간도 확대", S_2026_09_TOH),
    (date(2026, 10, 1), "세금", "조정대상지역 일시적 2주택 처분 기한 3년 → 2년(세제개편 시행령, 9-29 의결·10-01 시행). 갈아타기 때 기존 집 처분 기한", S_2026_10_TAX),
    (date(2025, 9, 7), "공급", "9·7 주택공급 확대방안: 2026~2030 수도권 135만호 착공(연 27만호), LH 직접 시행", S_2025_09_SUP),
    (date(2026, 1, 29), "공급", "1·29 도심 주택공급 확대·신속화: 수도권 도심 6만호(용산·과천 경마장·태릉CC 등)", S_2026_01_SUP),
    # 2026-11-02 추가: 정책 뉴스 후보(이슈 #90 10-29 신규택지)가 '8·13 후속'이라 원 대책부터 기사로 확인해 넣음
    (date(2026, 8, 13), "공급", "8·13 주택 신속공급 방안: 수도권 23만호+α(서울 강서·남양주·광주 신규택지), 수도권 그린벨트 토허 한시 지정, 공공택지 착공 68→37개월", S_2026_08_SUP),
    (date(2026, 10, 29), "공급", "10·29 수도권 신규택지 발표: 김포·구리·하남·의정부·고양 6곳 7.67만호(8·13 후속), 2030년 안 착공 목표", S_2026_10_SUP),
    # 2026-12-04 추가: 정책 감지가 '국회 통과' 기사를 못 잡아 빠짐(이슈 #206). 감지 규칙에 통과·가결·공포 추가
    (date(2026, 12, 2), "세금", "종부세·양도세 개정안 국회 통과(12-02 본회의): 실거주 1세대 1주택 기본공제 12억 → 14억, 비거주 1주택 12억 유지(8월 정부안 9억에서 후퇴), "
                              "공정시장가액비율 법정 하한 60 → 70%. 적용 시점은 기사마다 '내년부터' — 법 본문·국세청 공지 미확인. "
                              "조정대상지역 다주택 양도세 중과 완화(2027년 2주택 +5·3주택 이상 +10%p, 2028년 +10·15%p, 2029년부터 다시 +20·30%p), "
                              "장기보유특별공제는 2028년부터 거주 기간 중심(한도 2028년 20억·2029년부터 10억)", S_2026_12_TAX),
    # 2026-12-18 사용자 '정책 목록 고쳐줘': 오늘 국토부 발표(언론사 4곳 확인). 강남3구·용산 서울시 지정분(12-31 끝)은 연장 발표 못 찾음
    (date(2026, 12, 18), "토허", "서울 전역·경기 12곳 아파트 토허 2027-06-30 까지 6개월 연장(12-17 주정심·중도위), 규제지역 유지. 용산정비창 일대는 2027년 말까지", S_2026_12_TOH),
)


# 교차 확인(collector/provenance.py): 2026-11-10 부터 넣는 사건은 여기에 (날짜, 종류) → (다른 출처들, 확인한 날). 출처 합쳐 등급 C 이상이어야
# (tests/test_provenance.py). 그 전 사건은 출처 1곳(EVENTS 의 주소)으로 두고, 고칠 때 여기에 더한다
EVENT_MORE: dict[tuple[date, str], tuple[tuple[str, ...], date]] = {
    # 2026-12-11 사용자 '교차검증 강화': 2026-11-10 전 사건(출처 1곳)도 모두 정부 발표 또는 언론사 2곳 이상으로 보강(웹 검색 확인)
    (date(2019, 12, 17), "대출"): (("https://www.korea.kr/briefing/policyBriefingView.do?newsId=156366684", "https://news.mtn.co.kr/news-detail/2019121612504374488", "https://www.mt.co.kr/estate/2019/12/16/2019121614441949118",), date(2026, 12, 11)),
    (date(2022, 12, 1), "대출"): (("https://www.mt.co.kr/finance/2022/10/27/2022102715431951405", "https://www.segye.com/newsView/20221027516088",), date(2026, 12, 11)),
    (date(2025, 9, 8), "대출"): (("https://www.korea.kr/multi/visualNewsView.do?newsId=148954140", "https://biz.sbs.co.kr/amp/article/20000257796", "https://www.fnnews.com/news/202509071535227073",), date(2026, 12, 11)),
    (date(2025, 10, 29), "대출"): (("https://www.korea.kr/multi/visualNewsView.do?newsId=148951581", "https://biz.sbs.co.kr/amp/article/20000265138",), date(2026, 12, 11)),
    (date(2020, 6, 19), "규제지역"): (("https://www.korea.kr/special/policyCurationView.do?newsId=148865571", "https://www.newsis.com/view/NISX20200617_0001062685", "https://news.mtn.co.kr/news-detail/2020061710060542129",), date(2026, 12, 11)),
    (date(2020, 6, 23), "토허"): (("https://www.korea.kr/news/policyNewsView.do?newsId=148873757", "https://news.mtn.co.kr/news-detail/2020062310191050123", "https://www.newsis.com/view/NISX20200623_0001069403",), date(2026, 12, 11)),
    (date(2022, 11, 14), "규제지역"): (("https://www.korea.kr/news/policyNewsView.do?newsId=148908107", "https://www.newsis.com/view/NISX20221110_0002080623",), date(2026, 12, 11)),
    (date(2025, 2, 13), "토허"): (("https://mediahub.seoul.go.kr/archives/2013415", "https://biz.sbs.co.kr/amp/article/20000217581", "https://www.hankyung.com/article/2025021214001",), date(2026, 12, 11)),
    (date(2026, 5, 12), "토허"): (("https://www.newsis.com/view/NISX20260512_0003625913", "https://etoday.co.kr/news/view/2587221",), date(2026, 12, 11)),
    (date(2026, 8, 3), "세금"): (("https://mofe.go.kr/2026/taxlaw.do", "https://www.newsis.com/view/NISX20260803_0003733686", "https://www.khan.co.kr/article/202608031800021",), date(2026, 12, 11)),
    (date(2026, 10, 1), "세금"): (("https://www.taxtimes.co.kr/news/article.html?no=277069", "https://www.inews24.com/view/2010025", "https://www.ytn.co.kr/_ln/0102_202609291605446834",), date(2026, 12, 11)),
    (date(2025, 9, 7), "공급"): (("https://m.seoul.co.kr/news/2025/09/07/20250907500059", "https://biz.sbs.co.kr/amp/article/20000257796", "https://www.hankyung.com/article/2025090781851",), date(2026, 12, 11)),
    (date(2026, 1, 29), "공급"): (("https://www.hankyung.com/article/202601290457i", "https://news.tf.co.kr/read/economy/2287428.htm",), date(2026, 12, 11)),
    (date(2026, 8, 13), "공급"): (("https://www.mt.co.kr/estate/2026/08/14/2026081322080769942", "https://news.mtn.co.kr/news-detail/2026081311502212257", "https://m.seoul.co.kr/news/2026/08/13/20260813500100",), date(2026, 12, 11)),
    (date(2026, 10, 29), "공급"): (("https://www.korea.kr/news/policyNewsView.do?newsId=148974548", "https://www.seoul.co.kr/news/newsView.php?id=20261029500039",), date(2026, 12, 11)),
    # 2026-12-12 추가 사건의 다른 출처(웹 검색 확인)
    (date(2026, 4, 1), "대출"): (("https://biz.heraldcorp.com/article/10707507", "https://www.nongmin.com/article/20260401500410",
                                 "https://mobile.newsis.com/view/NISX20260401_0003574174"), date(2026, 12, 12)),
    (date(2026, 6, 30), "대출"): (("https://biz.newdaily.co.kr/site/data/html/2026/06/30/2026063000219.html",
                                  "https://www.dailian.co.kr/news/view/1661635"), date(2026, 12, 12)),
    (date(2026, 7, 15), "대출"): (("https://www.newsis.com/view/NISX20260715_0003709907", "https://biz.sbs.co.kr/amp/article/20000322668",
                                  "https://www.mt.co.kr/article/2026071519573084123", "https://view.asiae.co.kr/article/2026071510230308187"), date(2026, 12, 12)),
    (date(2026, 8, 13), "대출"): (("https://www.korea.kr/news/policyNewsView.do?newsId=148970396", "https://www.hankyung.com/article/2026081387076"),
                                  date(2026, 12, 12)),
    (date(2026, 12, 10), "대출"): (("https://www.etoday.co.kr/news/view/2659510", "https://www.mk.co.kr/article/12231111",
                                   "https://www.newspim.com/news/view/20261224000645", "https://biz.newdaily.co.kr/site/data/html/2026/12/10/2026121050127.html"), date(2026, 12, 31)),
    # 대상·예외·비율: 뉴시스 2건·뉴스핌 원문, 보증 비율 1-1 시행: 서울경제 제목(원문 403)
    (date(2027, 1, 1), "세금"): (("https://www.cbci.co.kr/news/articleView.html?idxno=640110", "https://hankyung.com/article/2026122995107",
                                  # 다주택 중과 완화 1-1 시행·세율: 국회 통과 뒤 기사 4곳(2027-01-01, 검색 요약문으로 확인, 원문은 못 엶). 2년 이상 보유: 뉴스핌·세니어머니
                                  "https://www.rcast.co.kr/news/articleView.html?idxno=32377", "https://www.asiatime.co.kr/article/20261228500046",
                                  "https://www.thepowernews.co.kr/view.php?ud=202701011433245372de3f0aa1be_7", "https://www.senmoney.co.kr/news/100689",
                                  "https://www.newspim.com/news/view/20260801000159"),
                                 date(2027, 1, 1)),   # 1-1 취득분부터·300만: CBC뉴스, 29일 본회의 처리: 파이낸셜뉴스·한국경제
    (date(2027, 1, 1), "대출"): (("https://www.newsis.com/view/NISX20260813_0003747198", "https://www.newspim.com/news/view/20260813000635",
                                 "https://www.sedaily.com/article/20133235"), date(2026, 12, 31)),
    (date(2026, 12, 18), "토허"): (("https://www.segye.com/newsView/20261218512579", "https://www.businesspost.co.kr/BP?command=article_view&num=454865",
                                  "https://www.senmoney.co.kr/news/articleView.html?idxno=39479"), date(2026, 12, 18)),
    (date(2025, 12, 30), "세금"): (("https://view.asiae.co.kr/article/2026010111292517317", "https://www.lawtimes.co.kr/news/articleView.html?idxno=216496"),
                                  date(2026, 12, 12)),
    (date(2026, 8, 26), "세금"): (("https://www.ebn.co.kr/news/articleView.html?idxno=1721787", "https://view.asiae.co.kr/article/2026082615560654640"),
                                 date(2026, 12, 12)),
    (date(2026, 12, 2), "세금"): (("https://www.mediapen.com/news/view/1141945", "https://www.shinailbo.co.kr/news/articleView.html?idxno=5090712",
                                  "https://www.intn.co.kr/news/articleView.html?idxno=3000709",
                                  # 다주택 양도세 중과 완화·장특공(2026-12-25 추가, 검색 요약문으로 확인)
                                  "https://biz.heraldcorp.com/article/10957479", "https://www.newsway.co.kr/news/view?ud=2026120223162341592"), date(2026, 12, 25)),
}

# 2026-12-11 사용자 '교차검증 강화': 지금 효력 있는 구역(ZONES)·대출 한도(LOAN_RULES)·다가오는 일정(UPCOMING)은 계산기·LTV·실거주 표시에
# 바로 쓰이므로 날짜와 관계없이 B·C 이상이어야 한다(tests/test_provenance.py). 원래 출처 주소 → (더한 출처들, 확인한 날). 2026-12-11 웹 검색으로 확인
SRC_MORE: dict[str, tuple[tuple[str, ...], date]] = {
    S_2026_12_TOH: (("https://www.segye.com/newsView/20261218512579", "https://www.businesspost.co.kr/BP?command=article_view&num=454865",
                     "https://www.senmoney.co.kr/news/articleView.html?idxno=39479"), date(2026, 12, 18)),
    S_2021_FOUR: (("https://news.seoul.go.kr/citybuild/archives/512421", "https://seoul.co.kr/news/economy/2021/04/21/20210421500159",
                   "https://www.newsis.com/view/NISX20210421_0001415230"), date(2026, 12, 11)),   # 서울시 21일 심의·27일 발효
    S_2025_03: (("https://www.molit.go.kr/USR/NEWS/m_71/dtl.jsp?id=95090779", "https://www.newsis.com/view/NISX20250319_0003104423",
                 "https://www.etoday.co.kr/news/view/2453872"), date(2026, 12, 11)),   # 원래 주소는 포털(다음) 옮김 기사
    S_2023_01: (("https://news.mtn.co.kr/news-detail/2023010315125170669", "https://www.segye.com/newsView/20230103515602"), date(2026, 12, 11)),
    S_2025_10_REG: (("https://www.seoul.co.kr/news/economy/estate/2025/10/16/20251016001004", "https://www.dt.co.kr/article/12022931",
                     "https://mobile.newsis.com/view/NISX20251015_0003363935"), date(2026, 12, 11)),   # 규제지역 16일·토허 20일 효력
    S_2026_06_REG: (("https://www.seoul.co.kr/news/economy/2026/07/01/20260701001005", "https://www.newsis.com/view/NISX20260630_0003689513"),
                    date(2026, 12, 11)),
    S_LOAN_1015: (("https://www.mt.co.kr/finance/2025/10/15/2025101507090160110", "https://news.mtn.co.kr/news-detail/2025101507523614845",
                   "https://www.newsis.com/view/NISX20251015_0003363029", "https://mobile.newsis.com/view/NISX20251017_0003366360",
                   "https://www.fnnews.com/news/202510171815396558"), date(2026, 12, 11)),   # 15억 이하 6억·25억 이하 4억·초과 2억, LTV 40%, 생애최초 70% 유지
    S_2025_09_GN: (("https://www.newsis.com/view/NISX20250917_0003333383", "https://www.etoday.co.kr/news/view/2507527"), date(2026, 12, 11)),
    S_2026_09_TOH: (("https://biz.sbs.co.kr/amp/article/20000335207", "https://www.hankyung.com/article/202609171789i"), date(2026, 12, 11)),
    # 2026-12-12: 계산기 DSR·취득세 감면 규칙과 다가오는 일정의 출처
    S_DSR_RATIO: (("https://www.korea.kr/multi/visualNewsView.do?newsId=148951581", "https://biz.sbs.co.kr/amp/article/20000265301"), date(2026, 12, 12)),
    S_2026_06_DSR: (("https://biz.newdaily.co.kr/site/data/html/2026/06/30/2026063000219.html", "https://www.dailian.co.kr/news/view/1661635"),
                    date(2026, 12, 12)),
    S_2026_12_DSRH1: (("http://www.dailypop.kr/news/articleView.html?idxno=105706",
                       "https://biz.newdaily.co.kr/site/data/html/2026/12/10/2026121050127.html"), date(2026, 12, 31)),
    S_2026_07_FSC: (("https://www.newsis.com/view/NISX20260715_0003709907", "https://biz.sbs.co.kr/amp/article/20000322668"), date(2026, 12, 12)),
    # 시행일 1-25: 팝콘뉴스·EBN, 2년·3년 중 낮은 금액: 팝콘뉴스·뉴스핌(뉴스핌 기사엔 시행일 없음). 1-1 로 쓴 기사도 있어(8월 금융위 자료) 확정 세칙이 나오면 다시 본다
    S_2026_12_DSR: (("http://www.popcornnews.net/news/articleView.html?idxno=145971", "https://www.newspim.com/news/view/20261224000645"), date(2026, 12, 30)),
    S_2026_11_GONGSI: (("https://www.fnnews.com/news/202612152121552186", "https://www.lawtv.kr/news/articleView.html?idxno=61485"),
                       date(2026, 12, 25)),
    S_TAX_DAY: (("https://biz.heraldcorp.com/article/10692761", "https://www.sidae.com/article/2026031915384397181"), date(2026, 12, 25)),
    S_2025_12_FIRST: (("https://view.asiae.co.kr/article/2026010111292517317", "https://www.lawtimes.co.kr/news/articleView.html?idxno=216496"),
                      date(2026, 12, 12)),
}

# 계산기 영향(2026-12-12 사용자 '싹 다 반영'): 무주택 첫 매수자의 대출 한도·DSR·취득세·갈아타기·보유세 계산에 영향이 있는 사건만 'calc'.
# 화면 '계산에 안 들어간 발표' 경고는 'calc' 이면서 화면 RULE.covers 에 없는 것만 띄운다(그 전엔 1주택 전세대출·은행 자본규제도 경고로 떠 늘 무시됨).
# 2025년부터의 대출·세금 사건은 여기 빠짐없이 적어야 한다(tests/test_policy.py)
CALC_EFFECT: dict[tuple[date, str], tuple[str, str]] = {
    (date(2025, 6, 28), "대출"): ("calc", "주담대 6억 한도·생애최초 LTV 70%"),
    (date(2025, 7, 1), "대출"): ("calc", "스트레스 DSR(이후 10·15 로 수도권 3%)"),
    (date(2025, 9, 8), "대출"): ("calc", "규제지역 LTV 40%"),
    (date(2025, 10, 16), "대출"): ("calc", "한도 6·4·2억, LTV, 스트레스 3%"),
    (date(2025, 10, 29), "대출"): ("none", "1주택자 전세대출"),
    (date(2026, 4, 1), "대출"): ("none", "다주택자 만기연장·금융권 총량"),
    (date(2026, 6, 30), "대출"): ("calc", "수도권 스트레스 3% 유지(DSR)"),
    (date(2026, 7, 15), "대출"): ("calc", "DSR 소득 산정 변경(2027-01)"),
    (date(2026, 8, 13), "대출"): ("none", "비거주 1주택자 전세보증"),
    (date(2026, 12, 10), "대출"): ("calc", "수도권 스트레스 3% 2027년 상반기 유지(은행 자본규제는 한도 규칙 아님)"),
    (date(2027, 1, 1), "세금"): ("calc", "40세 미만 생애최초 감면 300만(다주택 양도세는 첫 매수 계산과 무관)"),
    (date(2027, 1, 1), "대출"): ("none", "비거주 1주택자 전세대출(무주택 첫 매수엔 영향 없음)"),
    (date(2026, 12, 11), "대출"): ("calc", "DSR 소득 산정 1-25 시행 예고"),
    (date(2025, 12, 30), "세금"): ("calc", "생애최초 취득세 감면 연장"),
    (date(2026, 5, 10), "세금"): ("none", "다주택 양도세"),
    (date(2026, 8, 3), "세금"): ("none", "다주택 양도세·보유세 정부안"),
    (date(2026, 8, 26), "세금"): ("none", "개편안 단계(2027-01-01 시행 사건에서 봄)"),
    (date(2026, 10, 1), "세금"): ("calc", "갈아타기 일시적 2주택 처분 기한"),
    (date(2026, 12, 2), "세금"): ("calc", "종부세 1주택 공제(보유세 어림)"),
}


def sources_of(src: str) -> tuple[str, ...]:
    """원래 출처 + SRC_MORE 에 더한 출처."""
    return (src, *SRC_MORE.get(src, ((), None))[0])


# 다가오는 정책 일정(만료·마감). 텔레그램 주간 요약·화면 정책 목록에 D-day 로. 발표가 나면 ZONES·EVENTS 를 고치고 여기서 뺀다(2026-10-25 추가)
UPCOMING: tuple[tuple[date, str, str, str], ...] = (
    (date(2027, 6, 30), "토허", "서울 전역·경기 12곳 아파트 토허 연장분 끝(2026-12-18 발표)", S_2026_12_TOH),
    (date(2026, 12, 31), "토허", "강남3구·용산 아파트 토허(서울시 지정) 기간 끝 — 서울 전역 토허가 2027-06-30 까지 덮음", S_2025_09_GN),
    (date(2027, 12, 31), "토허", "토허 실거주 의무 유예(세입자 있는 주택) 신청 마감", S_2026_09_TOH),
    (date(2027, 12, 31), "토허", "용인 기흥·화성 동탄·구리 토허 기간 끝", S_2026_06_DTN),
    # 2026-12-12: 매수 계획(2027~28)에 바로 걸리는 대출·세금 날짜
    (date(2027, 6, 30), "대출", "수도권 주담대 스트레스 금리 3% 유지 기한(2027년 하반기 금리는 6월 말 발표)", S_2026_12_DSRH1),
    (date(2027, 1, 25), "대출", "DSR 소득 산정 변경 시행 예정(소득이 크게 오르면 2·3년 평균)", S_2026_12_DSR),
    (date(2028, 12, 31), "세금", "생애최초 주택 취득세 감면 끝(2028년 말 취득분까지)", S_2025_12_FIRST),
)


# 날짜가 정해져 있고 연장·해제 발표가 없는 일정(2026-12-25 사용자 '고치고 올리기'). 화면·주간 요약엔 UPCOMING 과 같이 나오고,
# 마감일 감시(deadline.WATCH)와 '일정 지남' 확인에는 안 들어간다. 지나면 저절로 사라진다 → 해마다 다음 해 날짜를 넣는다
CALENDAR: tuple[tuple[date, str, str, str], ...] = (
    (date(2027, 4, 30), "세금", "아파트 공시가격 확정(2027년 보유세가 정해짐, 미리 보기는 3월)", S_2026_11_GONGSI),
    (date(2027, 6, 1), "세금", "보유세 기준일(이날 집주인이 그해 세금을 냄, 전에 급매 가능)", S_TAX_DAY),
)


def upcoming(today: date, days: int = 120) -> list[tuple[date, str, str, str]]:
    return sorted(u for u in (*UPCOMING, *CALENDAR) if 0 <= (u[0] - today).days <= days)


def zones_for(region_code: str, umd_name: str | None, start: date, end: date, kind: str | None = None) -> list[Zone]:
    """[start, end] 기간에 이 단지(시군구·법정동)에 걸린 구역들. 'part' 구역은 같은 동이면 넣는다(단지가 들어가는지는 확인 필요)."""
    out = []
    for z in ZONES:
        if kind and z.kind != kind:
            continue
        if region_code not in z.region_codes:
            continue
        if z.umd_names is not None and umd_name not in z.umd_names:
            continue
        if (z.start is None or z.start <= end) and (z.end is None or z.end >= start):
            out.append(z)
    return out


def regulated_now(today: date) -> list[str]:
    """오늘 규제지역(조정대상지역·투기과열지구)인 시군구. LTV 40% 판정에 쓴다."""
    return sorted({c for z in ZONES if z.kind == "규제지역" and _on(z, today) for c in z.region_codes})


def toh_now(today: date) -> dict[str, list]:
    """오늘 토지거래허가구역인 시군구 → [동 목록(None = 시군구 전체), 설명]. 입지 사실표 '규제' 줄(2026-11-17 사용자: 첫 매수 실거주 의무)."""
    out: dict[str, list] = {}
    for z in ZONES:
        if z.kind == "토허" and _on(z, today):
            for c in z.region_codes:
                cur = out.get(c)
                if cur and cur[0] is None:
                    continue
                if z.umd_names is None:
                    out[c] = [None, z.note]
                else:
                    out[c] = [sorted(set((cur[0] if cur else []) + list(z.umd_names))), z.note]
    return out


def _on(z: Zone, d: date) -> bool:
    return (z.start is None or z.start <= d) and (z.end is None or z.end >= d)
