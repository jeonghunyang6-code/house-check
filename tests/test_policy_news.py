from datetime import date

from collector.policy_news import candidates, decisions, regions
from jobs.policy_news import issue_md

PUB = date(2026, 6, 30)
FRESH = "국토교통부는 화성시 동탄구와 용인시 기흥구, 구리시를 조정대상지역 및 투기과열지구로 신규 지정한다고 30일 밝혔다."


def test_decisions_fresh_and_stale():
    assert decisions(FRESH, PUB) == {"규제지역": {"41597", "41463", "41310"}}
    # 지난 일·추측은 결정이 아니다
    assert decisions("지난해 10월 서울 전역이 토지거래허가구역으로 지정된 이후 전세 매물이 줄었다.", date(2026, 10, 20)) == {}
    assert decisions("앞서 국토교통부는 7월 1일부터 동탄구를 투기과열지구로 지정했다.", date(2026, 10, 6)) == {}
    assert decisions("국토교통부는 7월 1일부터 동탄구를 투기과열지구로 지정했다.", date(2026, 10, 6)) == {}   # 다른 달 날짜
    assert decisions("정부가 토허구역 연장을 검토한다고 20일 밝혔다.", date(2026, 10, 20)) == {}
    assert decisions("정부는 15일 서울 전역을 토지거래허가구역으로 지정한다고 발표했다.", date(2025, 10, 15))["토허"] >= {"11110", "11680"}


def test_regions_word_start():
    assert regions("조정대상지역 및 투기과열지구로 지정") == set()     # '지구로' 의 '구로'
    assert regions("대출 규제 강화") == set()                         # 인천 강화군 아님
    assert regions("동탄·기흥·구리") == {"41597", "41463", "41310"}


def test_candidates_threshold_and_known():
    arts = [{"id": f"https://{p}/a", "pub": PUB, "text": FRESH} for p in ("a.kr", "b.kr")]
    assert candidates(arts, PUB) == []
    arts.append({"id": "https://www.c.kr/x", "pub": PUB, "text": FRESH})
    arts.append({"id": "https://c.kr/y", "pub": PUB, "text": FRESH})        # 같은 언론사는 한 번
    (c,) = candidates(arts, PUB)
    assert c.kind == "규제지역" and len(c.press) == 3 and c.region_codes() == ["41310", "41463", "41597"]
    assert c.known and c.known.startswith("2026-07-01")                    # 정책 이력에 이미 있음
    new = candidates([{**a, "pub": date(2027, 3, 3), "text": FRESH.replace("30일", "3일")} for a in arts], date(2027, 3, 3))
    assert new and new[0].known is None
    md = issue_md(new)
    assert "규제지역 · 2027-03-03 · 언론사 3곳" in md and "경기 구리시" in md


def test_rumor_denial_skipped():
    # 2026-11-06: 소문 해명 기사(허위 사실·수사 의뢰)는 결정 문장이 있어도 후보가 아니다
    rumor = "25억 초과 주택 대출 전면 금지?…국토부 \"허위 사실, 수사 의뢰\" " + FRESH
    arts = [{"id": f"https://{p}/a", "pub": PUB, "text": rumor} for p in ("a.kr", "b.kr", "c.kr")]
    assert candidates(arts, PUB) == []
    assert candidates([{**a, "text": FRESH, "title": "대출규제 풍문에 국토부 사실 아냐"} for a in arts], PUB) == []
    assert candidates([{**a, "text": FRESH} for a in arts], PUB)       # 해명 말이 없으면 그대로 후보


def test_land_permit_near_new_town_skipped():
    # 2026-11-03 경기 택지 주변 땅 허가구역 해제: 토허 후보 아님. 같은 문장의 공급(신규택지)은 그대로, 목동 택지개발지구 아파트 토허는 그대로
    d = date(2026, 11, 3)
    assert decisions("국토부는 김포아라 공공주택지구 일대 토지거래허가구역을 3일 재지정했다.", d) == {}
    assert "토허" not in decisions("정부는 신규 택지 주변 토지거래허가구역 324㎢를 3일 해제했다.", d)
    assert "토허" in decisions("서울시는 목동 택지개발지구 아파트를 토지거래허가구역으로 3일 재지정했다.", d)


def test_off_topic_and_non_capital():
    # 외국인·그린벨트 토허, 수도권 지역이 안 나오는 토허는 후보가 아니다
    assert decisions("포천시 전역을 외국인 토지거래허가구역으로 26일부터 지정한다고 밝혔다.", date(2025, 8, 26)) == {}
    d = date(2023, 5, 24)
    t = "세종시는 금남면 일원을 31일부터 토지거래허가구역으로 재지정한다고 24일 밝혔다."
    assert decisions(t, d) == {}                                            # 2026-12-11: 비수도권 지명 문장은 지역 규제에서 뺌
    assert candidates([{"id": f"https://{p}/a", "pub": d, "text": t} for p in ("a.kr", "b.kr", "c.kr")], d) == []


def test_legislature_passed():
    # 2026-12-02 종부세법 개정안 국회 통과를 못 잡음(이슈 #206) → 통과·가결 문장과 날짜 없는 '국회 통과' 제목도 결정으로
    d = date(2026, 12, 2)
    assert decisions("실거주 1주택자의 종부세 기본공제를 14억원으로 높이는 종부세법 개정안이 2일 국회 본회의를 통과했다.", d) == {"세금": set()}
    assert decisions("국회는 2일 본회의에서 종합부동산세법 개정안을 가결했다.", d) == {"세금": set()}
    assert decisions("[속보]종부세법 개정안 국회 본회의 통과…실거주 1주택 공제 12억→14억", d) == {"세금": set()}
    # 통과 전·조건·지난 일·제출은 결정이 아니다
    assert decisions("종부세법 개정안이 국회 문턱을 넘지 못하고 계류 중이다.", d) == {}
    assert decisions("종부세법 개정안이 국회를 통과하면 내년부터 시행된다.", d) == {}
    assert decisions("지난해 국회를 통과한 종부세 개편으로 세 부담이 줄었다.", d) == {}
    assert decisions("종부세 개편안 국회 통과 불발…연말 처리 무산", d) == {}
    assert decisions("정부는 종부세 개정안을 국회에 제출했다.", d) == {}


def test_queries_cover_holding_tax():
    from collector.policy_news import QUERIES
    assert any("종부세" in q for q in QUERIES) and any("국회" in q for q in QUERIES)


def test_non_capital_place_is_not_seoul():
    # 2026-12-11: '울산시, 강동관광단지 토허 재지정' 이 서울 강동구 토허로 자동 추가됨
    d = date(2026, 12, 10)
    t = "울산시는 북구 강동관광단지 일원을 토지거래허가구역으로 재지정한다고 10일 밝혔다."
    assert decisions(t, d) == {}
    arts = [{"id": f"https://www.{p}/a", "pub": d, "title": "울산 강동관광단지 토허구역 재지정", "text": t.replace("울산시는 ", "시는 ")}
            for p in ("a.kr", "b.kr", "c.kr")]
    assert candidates(arts, d) == []                                         # 제목이 비수도권이면 본문 문장만 걸려도 뺌
    assert "토허" in decisions("서울시는 강동구 아파트를 토지거래허가구역으로 10일 재지정했다.", d)


def test_outlet_counts_registered_domain():
    from collector.policy_news import headline_ok, press_of
    assert press_of("https://m.fnnews.com/a") == press_of("https://biz.fnnews.com/b") == "fnnews.com"
    arts = [{"id": u, "pub": PUB, "text": FRESH} for u in ("https://www.a.kr/1", "https://m.a.kr/2", "https://v.daum.net/v/3", "https://b.co.kr/4")]
    assert candidates(arts, PUB) == []                                       # a.kr 1곳 + b.co.kr 1곳, 포털은 안 셈
    assert headline_ok("대출", "고가주택 주담대 위험가중치 4배") and not headline_ok("토허", "제2우주센터 남고흥으로")
    assert not headline_ok("토허", "울산시, 강동관광단지 토지거래허가구역 재지정") and headline_ok("토허", "서울·울산 토허구역 지정")


def test_subscription_rules():
    # 2026-12-11: 청약 규칙 변경은 잡고, 단지 분양 일정(1순위 청약 접수)은 안 잡는다
    d = date(2026, 12, 15)
    got = decisions("국토교통부는 생애최초 특별공급 요건을 완화한 주택공급에 관한 규칙 개정안을 15일부터 시행한다고 밝혔다.", d)
    assert "청약" in got
    assert decisions("래미안 OO는 15일 1순위 청약 접수를 시행한다고 밝혔다.", d) == {}


def test_commentary_only_is_not_a_candidate():
    # 2026-12-24: 본문 한 줄에 결정 문장이 있어도 제목이 모두 해설·통계면 후보가 아니다
    d = date(2026, 12, 2)
    t = "종부세법 개정안이 2일 국회 본회의를 통과했다."
    arts = [{"id": f"https://{p}/a", "pub": d, "text": t, "title": "한국 재산세 비중 OECD 1위"} for p in ("a.kr", "b.kr", "c.kr")]
    assert candidates(arts, d) == []
    arts[2]["title"] = "종부세법 개정안 국회 통과"
    assert [c.kind for c in candidates(arts, d)] == ["세금"]
