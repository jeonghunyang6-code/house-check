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
