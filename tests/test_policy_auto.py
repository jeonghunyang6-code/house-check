from datetime import date

from collector import official as O
from jobs import policy_news as J

RSS = b"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>
<item><title>\xec\x88\x98\xeb\x8f\x84\xea\xb6\x8c \xec\x8b\xa0\xea\xb7\x9c\xed\x83\x9d\xec\xa7\x80 \xed\x9b\x84\xeb\xb3\xb4\xec\xa7\x80 6\xea\xb3\xb3 \xeb\xb0\x9c\xed\x91\x9c</title><link>https://www.korea.kr/a</link><pubDate>Thu, 29 Oct 2026 10:00:00 +0900</pubDate></item>
<item><title>bad date</title><pubDate>x</pubDate></item>
</channel></rss>"""


def test_official_parse_and_match():
    items = O.parse(RSS, "dept_molit.xml")
    assert [x["d"] for x in items] == ["2026-10-29"]                     # 날짜 못 읽은 항목은 버림
    assert O.match("공급", date(2026, 10, 30), items)["u"] == "https://www.korea.kr/a"   # ±1일
    assert O.match("공급", date(2026, 11, 2), items) is None             # 날짜 밖
    assert O.match("대출", date(2026, 10, 29), items) is None            # 종류 말이 없음


def test_official_fetch_keeps_going_when_a_feed_fails():
    def opener(req, timeout=0):
        if "fsc" in req.full_url:
            raise OSError("blocked")
        class R:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return RSS
        return R()
    items, errs = O.fetch(("https://x/dept_molit.xml", "https://x/dept_fsc.xml"), opener)
    assert len(items) == 1 and len(errs) == 1 and errs[0].startswith("dept_fsc.xml")


def test_title_and_message():
    assert J.title_of("[단독] 김포·구리: 신규택지 7만가구") == "김포·구리 신규택지 7만가구"
    assert len(J.title_of("가" * 80)) == 51
    msg = J.auto_msg([{"d": "2026-10-29", "kind": "공급", "n": 12, "title": "김포 <신규>"}])
    assert "• 10/29 공급 · 언론사 12곳: 김포 &lt;신규&gt;" in msg and "빼줘" in msg


def test_promote_and_save_pg():
    """0067·0082 + save(언론사 수 최대값 유지) + promote(5곳·이틀, 같은 사건 한 번). HC_TEST_PG_URL 이 있을 때만."""
    import os
    from pathlib import Path
    from collector.db import PsqlDb, select
    from collector.policy_news import Cand
    url = os.environ.get("HC_TEST_PG_URL")
    if not url:
        return
    root = Path(__file__).parent.parent
    db = PsqlDb(url)
    db.query("DROP TABLE IF EXISTS policy_news CASCADE;")
    for m in ("0067_policy_news.sql", "0082_policy_news_auto.sql"):
        db.query((root / "db" / "migrations" / m).read_text(encoding="utf-8"))
    def cand(first, n, last, kind="공급"):
        c = Cand(kind, first)
        c.press = {f"p{i}" for i in range(n)}
        c.titles = [(first, "[단독] 신규택지 발표", "https://p1.kr/a"), (first, "신규택지 6곳", "https://p2.kr/a"),
                    (first, "신규 택지 발표", "https://p3.kr/a"), (last, "후속", "https://p4.kr/b")]
        return c
    J.save(db, [cand(date(2026, 10, 29), 12, date(2026, 10, 30)), cand(date(2026, 10, 20), 6, date(2026, 10, 20), "대출")])
    J.save(db, [cand(date(2026, 10, 29), 4, date(2026, 10, 31))])          # 나중 실행: 3일 창이라 4곳만 보임
    row = select(db, "SELECT n_press, last_date::text l FROM policy_news WHERE kind = '공급'")[0]
    assert (int(row["n_press"]), row["l"]) == (12, "2026-10-31")
    J.save(db, [cand(date(2026, 10, 30), 7, date(2026, 10, 31))])          # 같은 사건이 첫날만 달리 한 줄 더
    got = J.promote(db, date(2026, 11, 2))
    assert [(r["kind"], r["d"]) for r in got] == [("공급", "2026-10-29")]   # 대출은 하루만 보도 → 안 됨, 10-30 줄은 같은 사건
    st = {(r["kind"], r["d"]): r["status"] for r in select(db, "SELECT kind, first_date::text d, status FROM policy_news")}
    assert st == {("공급", "2026-10-29"): "auto", ("공급", "2026-10-30"): "new", ("대출", "2026-10-20"): "new"}
    assert J.promote(db, date(2026, 11, 2)) == []                          # 두 번째 실행은 그대로
    # 2026-12-11: 제목이 그 종류 기사인 언론사가 3곳 미만이면 자동 추가 안 함(본문 한 줄에 스친 기사)
    c = cand(date(2026, 10, 10), 9, date(2026, 10, 11), "토허")
    c.titles = [(c.first, "제2우주센터 남고흥으로", "https://p1.kr/a"), (c.first, "울산 강동관광단지 토허 재지정", "https://p2.kr/a"),
                (c.first, "서울 토허구역 지정", "https://p3.kr/a"), (c.first, "토지거래허가 연장", "https://p4.kr/a")]
    J.save(db, [c])
    assert J.promote(db, date(2026, 10, 12)) == []
    # 2026-12-12: 이미 정책 이력에 있는 사건(known)은 'ignored', 처음엔 몰랐다가 나중에 known 이 붙어도 'ignored'
    k = cand(date(2026, 9, 1), 4, date(2026, 9, 1), "세금"); k.known = "2026-09-01 아는 사건"
    J.save(db, [k, cand(date(2026, 9, 10), 4, date(2026, 9, 10), "청약")])
    k2 = cand(date(2026, 9, 10), 4, date(2026, 9, 11), "청약"); k2.known = "2026-09-10 손으로 넣음"
    J.save(db, [k2])
    st = {(r["kind"], r["d"]): r["status"] for r in select(db, "SELECT kind, first_date::text d, status FROM policy_news WHERE first_date >= '2026-09-01' AND first_date < '2026-10-01'")}
    assert st == {("세금", "2026-09-01"): "ignored", ("청약", "2026-09-10"): "ignored"}


def test_watch_region_star():
    wr = {"11740"}
    assert J.star(["11740", "11710"], wr) == " ⭐관심 지역(서울 강동구)"
    assert J.star(["11710"], wr) == "" and J.star(None, wr) == ""
    msg = J.auto_msg([{"d": "2026-12-01", "kind": "대출", "n": 6, "title": "a", "regions": None},
                      {"d": "2026-12-02", "kind": "토허", "n": 7, "title": "b", "regions": "11740"}], wr)
    assert msg.index("12/02 토허") < msg.index("12/01 대출") and "⭐관심 지역" in msg   # 관심 지역 줄이 먼저


FSC_HTML = """<ul class="board-list"><li><div class="subject"><a href="/no010101/86123?srchCtgry=&curPage=1">
<span class="cate">보도자료</span> 고위험 주택담보대출 위험가중치 상향 등 「은행 자본규제 개선방안」</a></div>
<div class="info"><span class="date">2026-12-10</span></div></li>
<li><a href="/no010101/86120?curPage=1">금융위원회 정례회의 결과</a><span>2026-12-09</span></li>
<li><a href="/no010101/86120?curPage=1">금융위원회 정례회의 결과</a><span>2026-12-09</span></li>
<li><a href="#gnb-menu">주메뉴 바로가기</a></li></ul>"""


def test_fsc_list_parse_and_match():
    items = O.parse_fsc(FSC_HTML)
    assert [(x["d"], x["u"]) for x in items] == [("2026-12-10", "https://www.fsc.go.kr/no010101/86123?srchCtgry=&curPage=1"),
                                                ("2026-12-09", "https://www.fsc.go.kr/no010101/86120?curPage=1")]   # 같은 글 번호는 한 번
    assert "위험가중치" in items[0]["t"] and "<" not in items[0]["t"]
    assert O.match("대출", date(2026, 12, 10), items)["u"].endswith("86123?srchCtgry=&curPage=1")   # 위험가중치·주택담보(EXTRA)
    assert O.match("대출", date(2026, 12, 14), items) is None
    assert O.parse_fsc("<html>바뀐 모양</html>") == []
