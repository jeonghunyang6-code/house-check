"""청약 일정(0095, 2026-12-11 사용자 15번): 모집공고 상세 → 일정·링크, 주택형별 → 59형 분양가·생애최초 세대."""
import re
from pathlib import Path

from collector.presale import models_extra, parse_schedule


def test_parse_schedule_dates_and_link():
    it = {"SPSPLY_RCEPT_BGNDE": "2027-01-12", "SPSPLY_RCEPT_ENDDE": "20270113", "GNRL_RNK1_CRSPAREA_RCPTDE": "2027-01-14",
          "PRZWNER_PRESNATN_DE": "2027-13-40", "PBLANC_URL": "https://www.applyhome.co.kr/ai/aia/selectAPTLttotPblancDetail.do?houseManageNo=1",
          "HOUSE_DTL_SECD_NM": "민영", "RENT_SECD_NM": "분양주택"}
    s = parse_schedule(it)
    assert s["sp_start"] == "2027-01-12" and s["sp_end"] == "2027-01-13" and s["r1_start"] == "2027-01-14"
    assert s["win_date"] is None            # 이상한 날짜는 버림
    assert s["r1_end"] is None              # 없는 칸
    assert s["url"].startswith("https://www.applyhome.co.kr/") and s["dtl_type"] == "민영"
    assert parse_schedule({"PBLANC_URL": "javascript:alert(1)"})["url"] is None   # 청약홈 주소만
    assert parse_schedule({"PBLANC_URL": "https://evil.example/applyhome.co.kr/"})["url"] is None


def test_models_extra_59_and_first_home():
    items = [{"HOUSE_MANAGE_NO": "1", "HOUSE_TY": "059.9800A", "LTTOT_TOP_AMOUNT": "68,000", "LFE_FRST_HSHLDCO": "12", "SPSPLY_HSHLDCO": "40"},
             {"HOUSE_MANAGE_NO": "1", "HOUSE_TY": "059.9500B", "LTTOT_TOP_AMOUNT": "69500", "LFE_FRST_HSHLDCO": "3", "SPSPLY_HSHLDCO": "10"},
             {"HOUSE_MANAGE_NO": "1", "HOUSE_TY": "084.9900A", "LTTOT_TOP_AMOUNT": "92000", "LFE_FRST_HSHLDCO": "0", "SPSPLY_HSHLDCO": "20"},
             {"HOUSE_MANAGE_NO": "2", "HOUSE_TY": "084.0000", "LTTOT_TOP_AMOUNT": "110000"}]
    e = models_extra(items)
    assert e["1"] == {"price59_10k": 69500, "lfe_first": 15, "sp_total": 70}
    assert e["2"] == {"price59_10k": None, "lfe_first": None, "sp_total": None}   # 칸이 없으면 모름(0 아님)


def test_apt_card_uses_only_applyhome_links():
    """화면도 청약홈 주소만 링크로 연다(extract 를 거쳐도 한 번 더)."""
    t = Path(__file__).resolve().parents[1].joinpath("tools/prototype/template_v2.html").read_text(encoding="utf-8")
    body = t[t.index("function drawApt()"):t.index("watchChanged.push(drawApt)")]
    assert re.search(r"applyhome\\\.co\\\.kr", body)
    assert "rel=\"noopener noreferrer\"" in body


def test_extract_apt_query_on_postgres():
    """extract.py v2_apt 를 실제 psql 경로(rows_json 로 감쌈)로 돌림. 2026-12-11: 칸 별칭 't' 가 바깥 별칭과 겹쳐 행 대신 글자가 와서 빈 목록이 배포됨."""
    import os
    url = os.environ.get("HC_TEST_PG_URL")
    if not url:
        return
    from collector.db import PsqlDb, select
    root = Path(__file__).resolve().parents[1]
    db = PsqlDb(url)
    db.query("DROP TABLE IF EXISTS presale CASCADE;" + (root / "db/migrations/0034_presale.sql").read_text(encoding="utf-8").split("ALTER TABLE complex_metrics")[0])
    db.query((root / "db/migrations/0095_presale_schedule.sql").read_text(encoding="utf-8"))
    db.query("ALTER TABLE presale ADD COLUMN IF NOT EXISTS price84_10k INTEGER;"
             "INSERT INTO presale (house_no, name, address, households, move_in_ym, notice_date, updated, sched_at, dtl_type, rent_type, rcept_start, rcept_end, url) VALUES "
             "('1', '가', '경기도 하남시 천현동', 10, '202901', current_date, current_date, current_date, '국민', '분양주택', current_date, current_date + 3, 'https://www.applyhome.co.kr/x'),"
             "('2', '나', '경기도 하남시', 10, '202901', current_date, current_date, current_date, '민영', '분양전환 가능임대', current_date, current_date + 3, NULL),"
             "('3', '다', '서울특별시 강동구', 10, '202901', current_date - 60, current_date, current_date, '민영', '분양주택', current_date - 50, current_date - 45, NULL);")
    src = (root / "tools/prototype/extract.py").read_text(encoding="utf-8")
    code = src[src.index("    out['v2_apt'] = ["):src.index("except Exception as e:   # 0095")]
    code = "\n".join(line[4:] if line.startswith("    ") else line for line in code.splitlines())
    out: dict = {}
    exec(code, {"select": select, "db": db, "out": out})
    assert [r[:4] for r in out["v2_apt"]] == [["1", "가", "경기도 하남시 천현동", "국민"]]   # 임대·접수 끝난 공고는 빠짐
    db.query("DROP TABLE presale CASCADE;")


def test_notify_apt_new_on_postgres():
    """0096 tg_sent: 칸을 만들 때 이미 있던 공고는 알림 끝, 그 뒤 들어온 것 중 임대·끝난 공고는 알리지 않고 넘김."""
    import os
    url = os.environ.get("HC_TEST_PG_URL")
    if not url:
        return
    from collector.db import PsqlDb, select
    from jobs.notify import apt_new, mark_apt
    root = Path(__file__).resolve().parents[1]
    db = PsqlDb(url)
    db.query("DROP TABLE IF EXISTS presale CASCADE;" + (root / "db/migrations/0034_presale.sql").read_text(encoding="utf-8").split("ALTER TABLE complex_metrics")[0])
    db.query((root / "db/migrations/0095_presale_schedule.sql").read_text(encoding="utf-8") + "ALTER TABLE presale ADD COLUMN IF NOT EXISTS price84_10k INTEGER;")
    ins = ("INSERT INTO presale (house_no, name, address, households, move_in_ym, notice_date, updated, sched_at, dtl_type, rent_type, rcept_start, rcept_end) VALUES ")
    db.query(ins + "('0', '옛', '경기도 하남시', 10, '202901', current_date, current_date, current_date, '민영', '분양주택', current_date, current_date + 3);")
    db.query((root / "db/migrations/0096_presale_tg_sent.sql").read_text(encoding="utf-8"))
    db.query(ins + "('1', '가', '경기도 하남시 천현동', 10, '202901', current_date, current_date, current_date, '국민', '분양주택', current_date, current_date + 3),"
             "('2', '나', '경기도 하남시', 10, '202901', current_date, current_date, current_date, '민영', '분양전환 가능임대', current_date, current_date + 3),"
             "('3', '다', '서울특별시 강동구', 10, '202901', current_date - 60, current_date, current_date, '민영', '분양주택', current_date - 50, current_date - 45),"
             "('4', '라', '서울특별시 강동구', 10, '202901', current_date, current_date, NULL, '민영', '분양주택', NULL, NULL);")
    rows, hs = apt_new(db)
    assert [r["h"] for r in rows] == ["1"] and rows[0]["ok"] is True and sorted(hs) == ["1", "2", "3"]   # 4 = 일정 아직(다음 날 --recent 뒤)
    mark_apt(db, hs)
    assert apt_new(db) == ([], [])
    assert select(db, "SELECT count(*) n FROM presale WHERE tg_sent IS NULL")[0]["n"] == 1
    db.query("DROP TABLE presale CASCADE;")
