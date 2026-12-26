"""H4 호재 단계: 수도권 주요 철도 사업 (0046, jobs/policy.py 가 함께 적재). 손으로 관리한다.

📖 교통 호재는 중심업무지구(사대문·여의도·강남) 연결이 핵심, 어디서 타는지보다 어디서 내리는지 p.68~70, p.86~87
📖 지하철은 착공 후 들어가도 늦지 않다. 진짜 악재는 사업 취소(지연은 악재 아님) p.279~280, p.357~358
📖 도로·IC·쇼핑몰·병원 등은 아파트 호재가 아니다 p.74~75, p.277~278 → 여기엔 철도만 둔다

status: 계획(계획에만 있음·예타 전) / 확정(예타 통과·계획 승인) / 착공 / 개통 / 예타탈락(취소에 가까운 악재 신호)
단계·날짜는 2026-10-18 웹 검색 기사로 확인(source), 2026-11-10 사업마다 언론사 2곳 이상으로 다시 확인(more, collector/provenance.py). region_codes(지나는 시군구)는 노선 경로를 손으로 적은 것이라 확인 필요.
cbd: 이 노선으로 갈아타지 않고 내리는 업무지구 (사대문·여의도·강남). 없으면 빈 칸
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Project:
    name: str
    status: str
    status_date: date | None      # 그 단계가 된 날(개통일·착공일·승인일). 모르면 None
    outlook: str                  # 다음 단계 전망(기사 표현 그대로 요약)
    cbd: tuple[str, ...]
    region_codes: tuple[str, ...]
    source: str
    stations: tuple[str, ...] = ()   # 이 사업이 서는 역 중 이미 station 표에 좌표가 있는 역(기존·개통 역) 이름
    # 새로 생기는 역(가칭): (이름, 위도, 경도). 역 위치가 공개되지 않아 기사에 나온 지명(교차로·학교·광장)의 좌표로 대략 잡음(2026-10-26, 카카오 장소 검색).
    # 지도 표시용. H4 역세권(700m) 계산에는 쓰지 않는다
    new_stations: tuple[tuple[str, float, float], ...] = ()
    # 새 역(가칭)을 주소로: (이름, 주소). GitHub 자동 작업(station_geo.yml → jobs/station_geo.py)이 네이버 클라우드 Geocoding 으로 좌표를 찾아
    # station_geo 표(0084)에 두고, jobs/policy.py 가 new_stations 에 합친다(2026-11-15 사용자: 새 역 위치는 자동 작업으로 좌표 받기)
    geo_stations: tuple[tuple[str, str], ...] = ()
    # 교차 확인(collector/provenance.py, 2026-11-10~): 다른 출처, 확인한 날. 그 전 사업은 2026-10-18 웹 검색 확인(출처 1곳)
    more: tuple[str, ...] = ()
    checked: date = date(2026, 10, 18)

    @property
    def sources(self) -> tuple[str, ...]:
        return (self.source, *self.more)


PROJECTS: tuple[Project, ...] = (
    Project("GTX-A 운정중앙~서울역·수서~동탄", "개통", date(2024, 12, 28), "운행 중", ("사대문", "강남"),
            ("41480", "41287", "41281", "11380", "11140", "11680", "41135", "41463", "41597"), "https://www.newspim.com/news/view/20260608000776",
            stations=('운정중앙', '킨텍스', '대곡', '연신내', '서울', '수서', '성남', '구성', '동탄'),
            more=("https://www.etoday.co.kr/news/view/2432820", "https://www.newsis.com/view/NISX20241227_0003012601"), checked=date(2026, 11, 10)),
    Project("GTX-A 서울역~수서(삼성역)", "착공", None, "삼성역 기둥 80개 보강(2026-12-21 결정) → 2027-05~06 삼성역에 서지 않고 전 구간 연결 예정, 삼성역 정차는 2028-10보다 늦어짐",
            ("사대문", "강남"), ("11140", "11680"), "https://www.newspim.com/news/view/20260608000776",
            stations=('삼성',),
            more=("https://www.mt.co.kr/index.php/estate/2026/11/03/2026110310274951459", "https://www.hankyung.com/article/202611032921i",
                  "https://www.redaily.co.kr/news/articleView.html?idxno=18616", "https://www.khan.co.kr/article/202612212026015/"), checked=date(2026, 12, 26)),
    Project("GTX-B 인천대입구~마석", "착공", None, "개통 목표 2031(당초 2030)", ("여의도", "사대문"),
            ("28185", "28200", "28237", "41192", "11530", "11560", "11170", "11140", "11230", "11260", "41360"), "https://v.daum.net/v/20250302060029026",
            stations=('인천대입구', '인천시청', '부평', '부천종합운동장', '신도림', '여의도', '용산', '서울', '청량리', '망우', '별내', '평내호평', '마석'),
            more=("https://www.newsis.com/view/NISX20250401_0003122490", "https://news.ifm.kr/news/articleView.html?idxno=393383",
                  "https://www.fnnews.com/news/202612181616259746", "https://www.korearailroad.kr/news/articleView.html?idxno=232607"), checked=date(2026, 12, 26)),
    Project("GTX-C 덕정~수원", "착공", date(2026, 9, 15), "공사비 중재 뒤 공사 재개, 개통 목표 2031", ("강남",),
            ("41630", "41150", "11320", "11350", "11230", "11200", "11680", "11650", "41290", "41173", "41410", "41115", "41271"),
            "https://news.bizwatch.co.kr/article/real_estate/2026/09/14/0015",
            stations=('덕정', '의정부', '창동', '광운대', '청량리', '왕십리', '삼성', '양재', '과천', '인덕원', '금정', '수원', '상록수'),
            more=("https://www.sisajournal-e.com/news/articleView.html?idxno=423713", "https://www.dtoday.co.kr/news/articleView.html?idxno=763273"), checked=date(2026, 11, 10)),
    # 새 역 번지는 위키·지역 글 발췌(2026-12-26). 독산은 1호선 독산역이 아니라 시흥대로, 대림은 2·7호선 대림역이 아니라 대림삼거리에 따로 생김 → 기존 역에서 빼고 주소로 넣음
    # 한양대(사동 1636)는 글 1곳뿐. 장하는 '나중에 짓는 역'이라는 말과 '건설 중'이라는 말이 엇갈려 뺌
    Project("신안산선 안산·시흥~여의도", "착공", None, "광명 붕괴사고로 늦어져 개통 목표 2028 하반기(당초 2026) · 사고 구간 복구 준비 공사 중이라 더 늦을 수 있다는 보도", ("여의도",),
            ("11560", "11530", "11545", "41171", "41210", "41390", "41271", "41273"), "https://v.daum.net/v/t8umTEaeZj",
            stations=('여의도', '영등포', '신풍', '구로디지털단지', '석수', '광명', '시흥시청', '중앙'),
            geo_stations=(('도림사거리', '서울특별시 영등포구 도림동 243-12'), ('대림삼거리', '서울특별시 영등포구 대림동 980-1'), ('독산(시흥대로)', '서울특별시 금천구 독산동 292-3'),
                          ('시흥사거리', '서울특별시 금천구 시흥동 1000-48'), ('학온', '경기도 광명시 가학동 847-55'), ('매화', '경기도 시흥시 도창동 20-14'),
                          ('목감', '경기도 시흥시 조남동 253-5'), ('성포', '경기도 안산시 상록구 성포동 593-36'), ('호수', '경기도 안산시 단원구 고잔동 784'),
                          ('한양대(안산)', '경기도 안산시 상록구 사동 1636')),
            more=("https://www.segye.com/newsView/20260415526687", "https://v.daum.net/v/20260414124515661", "https://www.mt.co.kr/estate/2026/10/08/2026100722544643761",
                  "https://www.mt.co.kr/estate/2026/10/07/2026100610101827742"), checked=date(2026, 12, 26)),
    # 새 역 이름은 가칭(2026 주민 의견 수렴 중). 종암 = '숭례초 앞'(시정일보) → 학교 좌표, 창문여고·우이천은 레일.블루 좌표, 마장축산물시장은 '시장 바로 앞' → 시장 주소, 나머지는 위키 발췌 번지
    # 은행사거리는 위키 번지(중계동 391)가 긴 도로 땅이라 약 500m 어긋나서, 네거리를 둘러싼 단지(360·361·363·364번지) 좌표 가운데로 잡음. 115정거장(중계동 371)은 '중계주공 4·5단지 삼거리'와 맞음
    Project("동북선 왕십리~상계", "착공", None, "개통 목표 2028-08(2026-07 → 2027-11 → 다시 연기) · 공정 81%(2026-10)", (),
            ("11200", "11230", "11290", "11305", "11350"), "https://m.news.nate.com/view/20260312n31514",
            stations=('왕십리', '제기동', '고려대', '미아사거리', '월계', '하계', '상계'),
            new_stations=(('종암', 37.59452, 127.03530), ('창문여고', 37.61243, 127.03673), ('우이천', 37.62483, 127.05060), ('은행사거리', 37.64820, 127.07670)),
            geo_stations=(('마장축산물시장', '서울특별시 성동구 마장로31길 40'), ('종암경찰서', '서울특별시 성북구 종암동 3-70'), ('북서울꿈의숲', '서울특별시 강북구 번동 617-3'),
                          ('대진고', '서울특별시 노원구 하계동 266'), ('중계(115)', '서울특별시 노원구 중계동 371')),
            more=("http://www.dailypop.kr/news/articleView.html?idxno=104123", "https://www.electimes.com/news/articleView.html?idxno=351826",
                  "https://www.sisajournal-e.com/news/articleView.html?idxno=424921"), checked=date(2026, 12, 26)),
    Project("7호선 청라 연장", "착공", None, "1단계 개통 목표 2029 하반기(당초 2027) · 2단계는 2033 상반기 예상(당초 2029) · 공정 58%", ("강남",),
            ("28275",), "https://v.daum.net/v/20251226195401097",
            stations=('청라국제도시',),
            # 추가역(005-1) 공고 위치 = 청라동 6-14 일원(스타필드 청라). 루원시티(002) = 가정역 서쪽 약 500m(위키) → 가정역 좌표에서 계산.
            # 002-1·003 위치는 확인 못 함
            new_stations=(('루원시티', 37.52480, 126.66970),),
            geo_stations=(('신현동', '인천광역시 서구 신현동 290-22'), ('청라호수공원', '인천광역시 서구 청라동 1-791'),
                          ('청라국제업무단지', '인천광역시 서구 청라동 89-4'), ('스타필드 청라', '인천광역시 서구 청라동 6-14')),
            more=("https://www.incheon.go.kr/iurail/IU010301", "https://www.incheontoday.com/news/articleView.html?idxno=261474", "https://www.khan.co.kr/article/202606171538001",
                  "https://www.redaily.co.kr/news/articleView.html?idxno=18561", "https://m.joongdo.co.kr/view.php?key=20261216010005552",
                  "https://www.incheonilbo.com/news/articleView.html?idxno=1338580"), checked=date(2026, 12, 26)),   # 석남~청라국제도시(공항철도) 10.7km(etoday 1776673)
    Project("9호선 4단계(중앙보훈병원~고덕강일)", "착공", date(2023, 1, 3), "개통 목표 2028 · 공정 45%(2026-12)", ("강남", "여의도"),
            ("11740",), "https://www.infostockdaily.co.kr/news/articleView.html?idxno=187292",
            # 서울시 '중앙보훈병원 → 길동생태공원 앞 교차로 → 한영외고 → 고덕역(5호선) → 고덕강일1지구'(mediahub.seoul.go.kr/archives/2006605)
            stations=('고덕',),
            new_stations=(('길동생태공원', 37.53821, 127.15243), ('한영외고', 37.54813, 127.15722), ('고덕강일1지구', 37.56080, 127.17095)),
            more=("https://news.bizwatch.co.kr/article/real_estate/2023/01/03/0008", "https://www.khan.co.kr/article/202301031100001",
                  "https://www.ajunews.com/view/20261210171658058", "https://www.korearailroad.kr/news/articleView.html?idxno=229312"), checked=date(2026, 12, 26)),
    # 2026-12-18 사용자 '호재 목록 고쳐줘': 개통 목표가 기사마다 달라 규칙대로 범위(한국경제 '2030년 이후' · 재경일보 '2027 기본계획, 2035 개통 목표')
    Project("위례신사선", "확정", date(2026, 3, 10), "재정사업 전환 뒤 신속예타 통과, 기본계획 2027 수립 · 개통 목표 2030~2035(기사마다 다름)", ("강남",),
            ("11710", "41131", "41450", "11680"), "https://www.mt.co.kr/policy/2026/02/13/2026021308445848671",
            # '위례중앙광장 → 가락시장 → 학여울 → 삼성 → 청담 → 신사(3호선)', 11개 역(dailian.co.kr/news/view/1002940). 나머지 새 역 이름·위치는 확인 못 함
            stations=('가락시장', '학여울', '삼성', '청담', '신사'),
            new_stations=(('위례중앙광장', 37.47300, 127.14185),),
            more=("https://www.newspim.com/news/view/20260310001052", "https://www.newsis.com/view/NISX20260310_0003542416",
                  "https://www.hankyung.com/article/2026031018921", "https://news.jkn.co.kr/post/1159211"), checked=date(2026, 12, 18)),
    # 2026-12-26 추가(사용자 '고쳐서 올리기'). 12-18 민간투자사업심의위원회가 민간투자대상사업 지정·제3자 제안공고 의결(국토부 보도자료를 실은 기사들).
    # 정부과천청사 → 양재시민의숲에서 압구정 / 문정 법조타운으로 갈라짐, 28.25km·정거장 16곳. 세부 노선·역은 실시협약 때 확정(과천시는 주암지구 역을 요구) → 끝 역과 갈라지는 역만 넣음.
    # 법조타운 역 위치는 미정이라 서울동부지방법원 주소로 근사. 기사 원문은 이 환경에서 안 열려 검색 발췌로 확인
    Project("위례과천선(정부과천청사~압구정·법조타운)", "확정", date(2026, 12, 18), "사업자 모집 의결, 우선협상대상자 2027 2분기 · 실시협약 2028 · 착공 목표 2029 · 역 위치 미정", ("강남",),
            ("41290", "11650", "11680", "11710"), "https://www.hankyung.com/article/202612189548i",
            stations=('정부과천청사', '양재시민의숲', '압구정'),
            geo_stations=(('법조타운', '서울특별시 송파구 법원로 101'),),
            more=("https://www.hkbs.co.kr/news/articleView.html?idxno=841835", "http://www.conslove.co.kr/news/articleView.html?idxno=90579",
                  "https://www.khan.co.kr/article/202411071729001"), checked=date(2026, 12, 26)),
    # 2026-12-18 추가(사용자: 위례는 교통 개발도 봐야). 마천(5호선)~복정(8호선·수인분당) 본선 + 남위례(8호선) 지선, 5.4km·정거장 12곳 노면전차.
    # 업무지구 직결 아님(📖 p.68~70: 어디서 내리는지) → cbd 비움. 정거장 이름은 서울시·성남시가 정함(2024).
    # 위치는 위키 발췌 번지, 위례솔은 위례솔초, 덕수고는 학교 주소, 위례역사공원은 레일.블루 좌표로 근사(2026-12-26)
    Project("위례선 트램(마천~복정·남위례)", "착공", None, "공정 97%·시운전 중. 2026-12 개통 무산 → 2027-03 안전진단 뒤 상반기에 개통 일정 발표 예정", (),
            ("11710", "41131"), "https://www.khan.co.kr/article/202610282048005/",
            stations=('마천', '복정', '남위례'),
            new_stations=(('위례솔', 37.48701, 127.15059), ('위례중앙광장', 37.47300, 127.14185), ('위례역사공원', 37.47052, 127.14196)),
            geo_stations=(('북위례', '서울특별시 송파구 거여동 산71-14'), ('덕수고', '서울특별시 송파구 위례북로 10'), ('위례호수공원', '서울특별시 송파구 장지동 881-4'),
                          ('위례별', '서울특별시 송파구 장지동 917-20'), ('위례트램스퀘어', '경기도 성남시 수정구 창곡동 564-3'),
                          ('위례스마트시티', '경기도 성남시 수정구 창곡동 499-165')),
            more=("https://mediahub.seoul.go.kr/archives/2015526", "https://www.korearailroad.kr/news/articleView.html?idxno=114724"), checked=date(2026, 12, 18)),
    # 2026-11-09 추가(사용자 질문: 골든센트로 9호선 연장): 고덕강일 → 신강일(943, 강동) → 신미사(944, 하남) → 왕숙·진접2, 정거장 8곳(서울 1·하남 1·남양주 6).
    # 944 위치 = '미사강변 4·7·8단지 사이 미사강변대로 교차로'(기사)인데 좌표를 잡을 도구가 없어 new_stations 비움(구산성지 쪽 주민이 위치 변경 요구 중)
    # 2026-11-15 이름 '9호선 4단계 추가연장' → '9호선 5단계'(사용자 확인 요청): 서울시 공식 팩트브리핑(2026-07-22)이 '강동하남남양주선(9호선 5단계)',
    # MTN·뉴시스도 '5단계'. '4단계 추가연장'은 강동구가 서울 구간(고덕강일1지구~강일동 1.25km)을 부르던 이름.
    # 개통: 2025-07 경기도 '2031'(철도경제신문·기호일보) vs 2026-07 뉴시스 서울시 쪽 '2032 준공' → 규칙대로 범위
    Project("9호선 5단계(강동하남남양주선, 고덕강일~미사~진접2)", "확정", date(2024, 12, 24), "착공 목표 2027 상반기 · 개통 목표 2031~2032",
            ("강남", "여의도"), ("11740", "41450", "41360"), "https://mediahub.seoul.go.kr/archives/2018836",
            # 944(신미사) 잠정 위치 = 미사강변 4·7·8단지 사거리(경기일보 2024-08-08·하남일보). 8단지 주소(dorojuso.kr)로 근사. 943(신강일) = 강동공영차고지 근처 아리수로 → 차고지 주소(서울시설공단).
            # 945·947·950 은 위키 발췌 번지. 946(왕숙2)·948·949 는 위치 못 찾음
            geo_stations=(('신강일', '서울특별시 강동구 아리수로 426'), ('신미사', '경기도 하남시 미사강변대로 240'), ('다산지금', '경기도 남양주시 다산동 6246'),
                          ('왕숙', '경기도 남양주시 진건읍 진관리 496-8'), ('풍양', '경기도 남양주시 진접읍 연평리 540-1')),
            more=("https://news.mtn.co.kr/news-detail/2026032615491963683", "https://mobile.newsis.com/view/NISX20260728_0003726855",
                  "https://www.sijung.co.kr/news/articleView.html?idxno=405579", "https://www.seouland.com/arti/society/society_general/19684.html",
                  "https://www.redaily.co.kr/news/articleView.html?idxno=12924", "https://www.kihoilbo.co.kr/news/articleView.html?idxno=1152251"),
            checked=date(2026, 11, 15)),
    # 2026-12-23 추가(사용자 '3호선 연장 넣어줘'). 오금 → 하남시청 11.7km, 정거장 6곳(송파 방이동 1·감일 1·교산 3·하남시청). 새 노선이 아니라 3호선 연장이라 강남·사대문 직결.
    # 기사 원문은 이 환경에서 안 열려 검색 결과의 발췌로 확인. 1공구(서울)는 2026-08·12 두 번 유찰(MTN·토목신문), 2~4공구(경기)는 입찰 성립
    # 감일역(101정거장) = '감일백제로·감일순환로가 만나는 단샘초 삼거리'(경기일보·경인일보 2024) → 단샘초 좌표(elem_school)로 근사. 상업지구로 옮기자는 요구가 있었고 최종 확정 기사는 못 찾음
    # 100정거장 = 올림픽선수촌아파트 교차로(하남일보·뉴시스, 2024 확정) → 바로 옆 오륜초 좌표로 근사(수백 m 어긋날 수 있음).
    # 교산 3곳은 '예상' 위치만 있어 뺌. 오금은 이미 3호선이라 stations 에서 뺌
    Project("3호선 연장(송파하남선, 오금~하남시청)", "확정", date(2025, 7, 22), "서울 구간 공사 입찰 두 번 유찰(2026-12) · 착공 목표 2027 · 개통 목표 2032",
            ("강남", "사대문"), ("11710", "41450"), "https://m.korea.kr/news/policyNewsView.do?newsId=148946338",
            stations=('하남시청',),
            new_stations=(('올림픽선수촌', 37.51242, 127.13458), ('감일', 37.50704, 127.15872)),
            more=("https://www.incheontoday.com/news/articleView.html?idxno=305665", "https://www.hankyung.com/article/202507211082i",
                  "https://news.mtn.co.kr/news-detail/2026080316295668506", "https://www.cenews.co.kr/news/articleView.html?idxno=19814",
                  "https://www.kyeonggi.com/article/20240718580331", "https://www.kyeongin.com/article/1705129"),
            checked=date(2026, 12, 23)),
    # ── 2026-12-26 추가(사용자 '전체 철도망 착공중인거 반영'). 기사 원문은 이 환경에서 안 열려 검색 발췌로 확인.
    # 새 역 위치: 실시계획 고시 도면을 못 열어 기사·위키 발췌에 나온 번지나 옆 시설(학교·경기장)로 근사 → 전부 가칭. 위치를 못 찾은 역은 적지 않고 주석에 남김
    # 만안(석수동 KT 부근)은 레일.블루 좌표. 안양운동장은 기사 '비산동 운동장사거리' → 안양종합운동장 주소로 근사
    Project("월곶판교선(월곶~판교)", "착공", None, "개통 목표 2028~2029(기사마다 다름) · 공정 20%대 초반", (),
            ("41390", "41210", "41171", "41173", "41430", "41135"), "https://www.segye.com/newsView/20260420518553",
            stations=('월곶', '시흥시청', '광명', '안양', '인덕원', '판교'),
            new_stations=(('만안', 37.41294, 126.90970),),
            geo_stations=(('장곡', '경기도 시흥시 장곡동 918'), ('안양운동장', '경기도 안양시 동안구 평촌대로 389'),
                          ('청계', '경기도 의왕시 청계동 835-10'), ('서판교', '경기도 성남시 분당구 운중로 134')),
            more=("https://www.incheontoday.com/news/articleView.html?idxno=239599", "https://m.sedaily.com/amparticle/14028724",
                  "https://www.mt.co.kr/policy/2024/04/01/2024040111172887267"), checked=date(2026, 12, 26)),
    # 아주대삼거리(109정거장)는 '우만동 447, 아주대삼거리 지하'(위키). 월드컵경기장 역은 신분당선 연장과 환승
    Project("인덕원동탄선(인덕원~동탄)", "착공", None, "개통 목표 2029 · 12개 공구 모두 공사 중, 공정 20%(2026-07)", (),
            ("41173", "41430", "41111", "41115", "41117", "41463", "41595", "41597"), "https://www.kyeongin.com/article/1769309",
            stations=('인덕원', '영통', '동탄'),
            new_stations=(('기산반월', 37.22359, 127.05923),),   # '화성반월초 네거리' → 학교 좌표
            geo_stations=(('농수산물시장', '경기도 안양시 동안구 흥안대로 313'), ('호계사거리', '경기도 안양시 동안구 호계동 1023'), ('오전', '경기도 의왕시 오전동 45-4'),
                          ('의왕시청', '경기도 의왕시 고천동 293'), ('북수원', '경기도 수원시 장안구 파장동 128-10'), ('장안구청사거리', '경기도 수원시 장안구 조원동 826'),
                          ('월드컵경기장', '경기도 수원시 팔달구 월드컵로 310'), ('아주대삼거리', '경기도 수원시 팔달구 우만동 447'),
                          ('원천', '경기도 수원시 영통구 원천동 452-69'), ('흥덕', '경기도 용인시 기흥구 영덕동 1142'),
                          ('서천', '경기도 용인시 기흥구 서천동 753'), ('능동', '경기도 화성시 능동 444-4'), ('반송', '경기도 화성시 반송동 233-2')),
            more=("https://www.segye.com/newsView/20260511517676", "https://www.redaily.co.kr/news/articleView.html?idxno=13534"), checked=date(2026, 12, 26)),
    # 구운 = 기본계획의 구운오거리(구운오거리 단속카메라 공개 좌표). 호매실은 '금곡동 중심상업지역'까지만 나와 그 안 오피스텔 주소로 근사
    Project("신분당선 연장(광교~호매실)", "착공", None, "개통 목표 2029-12 · 공정 10%대(2026-10)", ("강남",),
            ("41117", "41115", "41111", "41113"), "https://www.segye.com/newsView/20260219516970",
            stations=('광교중앙', '화서'),
            new_stations=(('수성중사거리', 37.29480, 127.01218), ('구운', 37.28146, 126.97349)),   # 수성중학교 좌표
            geo_stations=(('월드컵경기장', '경기도 수원시 팔달구 월드컵로 310'), ('호매실', '경기도 수원시 권선구 금곡로197번길 23')),
            more=("https://www.suwonnews.co.kr/news/articleView.html?idxno=36193", "https://www.redaily.co.kr/news/articleView.html?idxno=10431"), checked=date(2026, 12, 26)),
    # 신월 = 화곡로입구교차로(신월동 258, 위키), 상암은 상암고 주소로 근사. 성산은 '성산2교 조금 동쪽'까지만 나와 뺌. 덕은은 덕은한강초 좌표로 근사
    Project("대장홍대선(부천 대장~홍대입구)", "착공", date(2025, 12, 15), "개통 목표 2031 하반기 · 홍대입구역 위치 소송 중이라 늦어질 수 있음", (),
            ("41196", "11470", "11500", "41281", "11440"), "https://m.go.seoul.co.kr/news/publicnews/2026/08/21/20260821500017",
            stations=('원종', '화곡', '가양', '홍대입구'),
            new_stations=(('덕은', 37.58146, 126.86366),),
            geo_stations=(('대장', '경기도 부천시 오정구 대장동 618-1'), ('오정', '경기도 부천시 오정구 오정동 56'), ('고강', '경기도 부천시 오정구 고강동 466'),
                          ('신월', '서울특별시 양천구 신월동 258'), ('강서구청', '서울특별시 강서구 화곡로 302'), ('상암', '서울특별시 마포구 월드컵북로 445')),
            more=("https://news.jkn.co.kr/post/1152462", "https://www.redaily.co.kr/news/articleView.html?idxno=16298"), checked=date(2026, 12, 26)),
    # 끝 역(옥정)은 고읍동 장거리교차로 남쪽(위키) → 고읍로가 시작하는 곳 옆 한양수자인(고읍로 11-7) 좌표로 근사. 단속카메라 번지(459)는 도로 땅이라 남쪽으로 600m 어긋남
    Project("7호선 연장(도봉산~옥정)", "착공", None, "개통 목표 2027(연말, 당초 2026) · 터널 모두 뚫림(2026-01)", ("강남",),
            ("41150", "41630"), "https://www.kyeonggi.com/article/20260108580306",
            stations=('도봉산', '장암', '탑석'),
            new_stations=(('옥정(고읍)', 37.80262, 127.08060),),
            more=("https://v.daum.net/v/20251215171003877", "https://www.incheonilbo.com/news/articleView.html?idxno=1304318"), checked=date(2026, 12, 26)),
    # 강남 직결은 아님(옥정에서 갈아탐) → cbd 비움. 옥정중앙은 '옥정지구 중심'이라 옥정초 좌표로 근사. 소흘(이가팔리)·대진대(선단동)는 동네 이름까지만 나와 뺌
    Project("7호선 연장(옥정~포천)", "착공", None, "개통 목표 2031 · 옥정에서 갈아타야 함", (),
            ("41630", "41650"), "https://www.sedaily.com/article/14044999",
            new_stations=(('옥정중앙', 37.82335, 127.08842),),
            geo_stations=(('포천', '경기도 포천시 군내면 구읍리 730-10'),),
            more=("https://www.redaily.co.kr/news/articleView.html?idxno=11761", "https://www.kyeonggi.com/article/20250220580280"), checked=date(2026, 12, 26)),
    # 국토부 고시(molit.go.kr 행정규칙 18136): 선덕고교입구 교차로, 방학동 성원아파트사거리, 방학역(1호선). 성원아파트 = complexes 좌표
    Project("우이신설선 연장(솔밭공원~방학)", "착공", date(2025, 11, 24), "개통 목표 2032", (),
            ("11305", "11320"), "https://www.hankyung.com/article/202511241697i",
            stations=('솔밭공원', '방학'),
            new_stations=(('성원아파트사거리', 37.66185, 127.03571),),
            geo_stations=(('선덕고', '서울특별시 도봉구 시루봉로 53'),),
            more=("https://www.newdaily.co.kr/site/data/html/2025/11/24/2025112400076.html", "https://www.molit.go.kr/USR/I0204/m_45/dtl.jsp?idx=18136"), checked=date(2026, 12, 26)),
    Project("GTX-A 창릉역", "착공", None, "개통 목표 2030(당초 2027) · 이미 다니는 GTX-A 중간에 새 역", ("사대문", "강남"),
            ("41281",), "https://www.etoday.co.kr/news/view/2630034",
            geo_stations=(('창릉', '경기도 고양시 덕양구 용두동 792-3'),),
            more=("https://www.redaily.co.kr/news/articleView.html?idxno=14005", "https://www.mygoyang.com/news/articleView.html?idxno=90520"), checked=date(2026, 12, 26)),
    Project("서해선 서화성~원시", "착공", None, "공정 96% · 2026-03 개통이 미뤄져 신호 공사 중, 2027년으로 넘어갈 전망", (),
            ("41273", "41591"), "https://v.daum.net/v/20260322183523603",
            stations=('원시',),
            geo_stations=(('서화성', '경기도 화성시 남양읍 송산비봉로 398'),),
            more=("https://www.redaily.co.kr/news/articleView.html?idxno=10677", "https://gits.gg.go.kr/web/newboard/3386.do?mode=view&schBcode=&schCon=&schStr=&schType=list&pageIndex=1&pageUnit=8&idx=196596047"),
            checked=date(2026, 12, 26)),
    # KTX 두 사업은 출퇴근 노선이 아님(📖 p.68~70: 업무지구로 내리는지) → cbd 비움
    Project("인천발 KTX(송도·초지·어천)", "착공", None, "시험운행 중, 개통 목표 2027 상반기(당초 2026-12)", (),
            ("28185", "41273", "41593"), "https://www.k-today.com/news/articleView.html?idxno=11113",
            stations=('송도', '초지', '어천'),
            more=("https://biz.heraldcorp.com/article/10875467", "https://www.redaily.co.kr/news/articleView.html?idxno=16258"), checked=date(2026, 12, 26)),
    Project("수원발 KTX(수원역)", "착공", None, "공정 98%, 개통 목표 2027 상반기(당초 2026-12)", (),
            ("41115", "41113"), "https://www.asiatoday.co.kr/kn/view.php?key=20261214010005503",
            stations=('수원',),
            more=("https://www.redaily.co.kr/news/articleView.html?idxno=15525",), checked=date(2026, 12, 26)),
    Project("경강선 여주~원주", "착공", None, "개통 목표 2028~2029(기사마다 다름) · 공정 33%", (),
            ("41670",), "https://www.newstown.co.kr/news/articleView.html?idxno=714821",
            stations=('여주',),
            more=("http://www.shinailbo.co.kr/news/articleView.html?idxno=1812850", "https://www.incheonin.com/news/articleView.html?idxno=99312"), checked=date(2026, 12, 26)),
    # 2026-04-17 경기 구간(2·3공구) 실시계획 승인·고시, '5월 착공 예정' 보도까지만 있고 실제 공사 시작 기사는 못 찾음 → 착공이 아니라 확정. 강남 세곡 쪽 1공구는 민원으로 뒤로 밀림
    Project("수서광주선(수서~모란~경기광주)", "확정", date(2026, 4, 17), "경기 구간 공사 승인(2026-04), 실제 착공은 확인 못 함 · 강남 구간은 민원으로 늦어짐 · 개통 목표 2030", ("강남",),
            ("11680", "41131", "41133", "41610"), "https://www.hankyung.com/article/2026041788161",
            stations=('수서', '모란', '경기광주'),
            more=("https://www.kyeonggi.com/article/20260419580184", "https://www.ikld.kr/news/articleView.html?idxno=333030"), checked=date(2026, 12, 26)),
    Project("서부선 새절~서울대입구", "계획", None, "민자 우선협상대상자 지위 취소(2026-04 착수 · 07 확정), 재공고 준비 중(안 되면 재정 전환)", ("여의도",),
            ("11380", "11410", "11440", "11560", "11590", "11620"), "https://www.fnnews.com/news/202610100050441724",
            stations=('새절', '신촌', '여의도', '노량진', '장승배기', '서울대입구'),
            more=("https://www.mt.co.kr/policy/2026/04/01/2026033116543861758", "https://www.ajunews.com/view/20260401145352010"), checked=date(2026, 11, 10)),
    Project("강북횡단선 목동~청량리", "계획", None, "2024 예타 탈락 → 2026-06 제3차 도시철도망 계획에 정거장 2개 줄여 재추진(국토부 승인·예타 남음)", (),
            ("11470", "11440", "11410", "11110", "11290", "11230"), "https://www.fnnews.com/news/202610100050441724",
            more=("https://www.sedaily.com/article/20054274", "https://www.munhwa.com/article/11594727"), checked=date(2026, 11, 10)),
    Project("신분당선 서북부 연장(용산~삼송)", "예타탈락", date(2023, 8, 23), "GTX-A·3호선과 겹쳐 예타 탈락(B/C 0.36), 서울시 대안 노선 검토", ("사대문",),
            ("11170", "11140", "11110", "11380", "41281"), "https://www.hankyung.com/article/2023082985881",
            more=("https://mobile.newsis.com/view/NISX20230823_0002423724", "https://m.go.seoul.co.kr/news/2023/08/22/20230822500138"), checked=date(2026, 11, 10)),
)

STATUS_ORDER = ("개통", "착공", "확정", "계획", "예타탈락")
RULE = {
    "개통": "이미 가격에 반영된 편",
    "착공": "📖 착공 뒤 들어가도 늦지 않다(p.279~280). 지연은 악재가 아니다",
    "확정": "착공 전이라 기대 단계. 📖 착공 전 기대만으로 사지 마라(p.279~280)",
    "계획": "계획만 있는 단계. 📖 착공 전 기대만으로 사지 마라(p.279~280)",
    "예타탈락": "📖 진짜 악재는 사업 취소(p.279~280, p.357~358). 재추진 여부 확인",
}


def projects_at(station: str) -> list[Project]:
    return [p for p in PROJECTS if station in p.stations]


def projects_for(region_code: str) -> list[Project]:
    """이 시군구를 지나는 사업, 단계 순(개통 → 착공 → 확정 → 계획 → 예타탈락)."""
    return sorted((p for p in PROJECTS if region_code in p.region_codes), key=lambda p: STATUS_ORDER.index(p.status))
