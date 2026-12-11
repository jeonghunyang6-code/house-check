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
         "10·15 대책, 서울 전역·경기 12곳 아파트. 고시 기간 2026-12-31(연장 여부 미정, 2026-09 보도)", S_2025_10_TOH),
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

# 지금 적용되는 주담대 제도 상한 (시안 계산기 loanCap 과 같아야 한다). 생애최초·서민 실수요자 예외, DSR 은 넣지 않는다(은행 확인)
LOAN_RULES = {
    "asof": date(2025, 10, 16),
    "price_caps": ((150000, 60000), (250000, 40000), (None, 20000)),   # (집값 상한 만원, 대출 상한 만원) 수도권·규제지역
    "ltv": {"규제지역": 0.4, "그 밖 수도권": 0.7, "생애최초": 0.7},   # 생애최초는 10·15 뒤에도 규제지역 70% 유지(금융위 설명, 2026-12-11 기사 3곳 확인)
    "source": S_LOAN_1015,
}

EVENTS: tuple[tuple[date, str, str, str], ...] = (
    (date(2019, 12, 17), "대출", "12·16 대책: 투기·투기과열지구 15억 초과 아파트 주담대 금지, 9억 초과분 LTV 20%", S_LOAN_2019),
    (date(2022, 12, 1), "대출", "15억 초과 아파트 주담대 허용, 무주택·1주택 LTV 50%(12월 시행, 날짜는 1일로 둠)", S_LOAN_2022),
    (date(2025, 7, 1), "대출", "스트레스 DSR 3단계(수도권·규제지역, 가산금리 1.5%p)", S_LOAN_DSR3),
    (date(2025, 6, 28), "대출", "6·27 대책: 수도권·규제지역 주택구입 주담대 6억 한도, 6개월 안 전입, 생애최초 LTV 70%", S_LOAN_0627),
    (date(2025, 9, 8), "대출", "9·7 대출수요 추가 관리: 규제지역 LTV 50→40%, 수도권·규제지역 1주택자 전세대출 한도 2억, 주택매매·임대사업자 주담대 금지(2026-10-21 정책 감지 시험에서 찾음)", S_LOAN_0907),
    (date(2025, 10, 16), "대출", "10·15 대책: 주담대 한도 15억 이하 6억·25억 이하 4억·초과 2억, 규제지역 LTV 40%, 스트레스 금리 하한 3%", S_LOAN_1015),
    (date(2025, 10, 29), "대출", "1주택자 수도권·규제지역 전세대출 이자 DSR 반영", S_LOAN_1015_JS),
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
    (date(2026, 5, 10), "세금", "다주택자 양도세 중과 재시행: 유예 5월 9일 종료(그 전 계약분은 잔금 기한 예외)", S_2026_05_TAX),
    (date(2026, 5, 12), "토허", "토허 구역 실거주 의무 유예를 세입자 있는 주택 전체로 확대: 무주택 매수자, 2026-12-31까지 허가 신청, 늦어도 2028-05-11 입주", S_2026_05_TOH),
    (date(2026, 7, 1), "규제지역", "용인 기흥·화성 동탄·구리 규제지역(6-30 발표)", S_2026_06_REG),
    (date(2026, 7, 5), "토허", "용인 기흥·화성 동탄·구리 아파트 토지거래허가(~2027-12-31)", S_2026_06_DTN),
    (date(2026, 8, 3), "세금", "2026 세제개편안(8·3): 다주택 양도세 중과 한시 완화(2주택 +20→5%p, 3주택 +30→10%p, 2028년 10·15%p), 보유세 강화. 정부안 발표 단계(입법 미확인, 종부세 부분은 2026-12-02 국회에서 수정 통과). 7-31 은 사전 보도, 정부 발표는 8-03", S_2026_07_TAX),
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
    (date(2026, 12, 2), "세금", "종부세법 개정안 국회 통과(12-02 본회의): 실거주 1세대 1주택 기본공제 12억 → 14억, 비거주 1주택 12억 유지(8월 정부안 9억에서 후퇴), "
                              "공정시장가액비율 법정 하한 60 → 70%. 적용 시점은 기사마다 '내년부터' — 법 본문·국세청 공지 미확인", S_2026_12_TAX),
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
    (date(2026, 12, 2), "세금"): (("https://www.mediapen.com/news/view/1141945", "https://www.shinailbo.co.kr/news/articleView.html?idxno=5090712",
                                  "https://www.intn.co.kr/news/articleView.html?idxno=3000709"), date(2026, 12, 4)),
}

# 2026-12-11 사용자 '교차검증 강화': 지금 효력 있는 구역(ZONES)·대출 한도(LOAN_RULES)·다가오는 일정(UPCOMING)은 계산기·LTV·실거주 표시에
# 바로 쓰이므로 날짜와 관계없이 B·C 이상이어야 한다(tests/test_provenance.py). 원래 출처 주소 → (더한 출처들, 확인한 날). 2026-12-11 웹 검색으로 확인
SRC_MORE: dict[str, tuple[tuple[str, ...], date]] = {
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
}


def sources_of(src: str) -> tuple[str, ...]:
    """원래 출처 + SRC_MORE 에 더한 출처."""
    return (src, *SRC_MORE.get(src, ((), None))[0])


# 다가오는 정책 일정(만료·마감). 텔레그램 주간 요약·화면 정책 목록에 D-day 로. 발표가 나면 ZONES·EVENTS 를 고치고 여기서 뺀다(2026-10-25 추가)
UPCOMING: tuple[tuple[date, str, str, str], ...] = (
    (date(2026, 12, 31), "토허", "서울 전역·경기 12곳 아파트 토허 고시 기간 끝(연장·해제 발표 대기)", S_2025_10_TOH),
    (date(2026, 12, 31), "토허", "강남3구·용산 아파트 토허 기간 끝(2025-09 연장분)", S_2025_09_GN),
    (date(2027, 12, 31), "토허", "토허 실거주 의무 유예(세입자 있는 주택) 신청 마감", S_2026_09_TOH),
    (date(2027, 12, 31), "토허", "용인 기흥·화성 동탄·구리 토허 기간 끝", S_2026_06_DTN),
)


def upcoming(today: date, days: int = 120) -> list[tuple[date, str, str, str]]:
    return [u for u in UPCOMING if 0 <= (u[0] - today).days <= days]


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
