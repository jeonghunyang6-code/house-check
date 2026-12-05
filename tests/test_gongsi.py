"""jobs/gongsi.py 공시가격 집계, 계획 탭 propTax(재산세) 계산."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from jobs.gongsi import aggregate, jibun_key, norm_jibun, same_name, summarize

TMPL = Path(__file__).resolve().parent.parent / "tools/prototype/template_v2.html"


def test_norm_jibun():
    assert norm_jibun("1162") == "1162"
    assert norm_jibun("0693-0001") == "693-1"
    assert norm_jibun("693-0") == "693"
    assert norm_jibun("산12-3") == "산12-3"
    assert norm_jibun("가-238") is None
    assert jibun_key("1132010500", "0069", "0001", "1") == ("1132010500", "산69-1")   # 특수지코드 1 = 산
    assert norm_jibun(None) is None
    assert jibun_key("1174010900", "0693", "0001") == ("1174010900", "693-1")
    assert jibun_key("1174010900", "0693", "0000") == ("1174010900", "693")


def test_aggregate_summarize():
    want = {("1174010900", "693-1"): ["A"]}
    rows = [
        {"법정동코드": "1174010900", "특수지코드": "0", "본번": "0693", "부번": "0001", "전용면적": "59.97", "공시가격": "600000000"},
        {"법정동코드": "1174010900", "특수지코드": "0", "본번": "0693", "부번": "0001", "전용면적": "59.5", "공시가격": "640000000"},
        {"법정동코드": "1174010900", "특수지코드": "0", "본번": "0693", "부번": "0001", "전용면적": "84.9", "공시가격": "900000000"},
        {"법정동코드": "1174010900", "특수지코드": "1", "본번": "0693", "부번": "0001", "전용면적": "59.9", "공시가격": "1"},   # 산 693-1 은 다른 땅
        {"법정동코드": "2611010100", "특수지코드": "0", "본번": "0693", "부번": "0001", "전용면적": "59.9", "공시가격": "1"},   # 수도권 밖
        {"법정동코드": "1174010900", "특수지코드": "0", "본번": "0700", "부번": "0000", "전용면적": "59.9", "공시가격": "1"},   # 모르는 지번
    ]
    assert summarize(aggregate(rows, want), 2026) == [("A", 59, 2026, 2, 62000, 60000, 64000), ("A", 84, 2026, 1, 90000, 90000, 90000)]


def test_road_fallback_needs_same_name():
    want = {("1168010300", "189"): ["OLD"]}
    road = {("11680", "삼성로14"): [("OLD", "개포주공4단지")], ("11740", "아리수로375"): [("NEW", "고덕풍경채어바니티")]}
    rows = [
        # 재건축 뒤 같은 도로명의 새 단지 → 옛 단지에 안 붙임
        {"법정동코드": "1168010300", "특수지코드": "0", "본번": "1284", "부번": "0", "도로명주소": "서울특별시 강남구 삼성로 14", "단지명": "개포자이프레지던스", "전용면적": "59.9", "공시가격": "1500000000"},
        # 블록 지번(특수지 6) 신축 → 도로명 + 이름으로 붙임
        {"법정동코드": "1174010200", "특수지코드": "6", "본번": "3", "부번": "1", "도로명주소": "서울특별시 강동구 아리수로 375", "단지명": "고덕풍경채어바니티", "전용면적": "84.9", "공시가격": "800000000"},
    ]
    assert dict(aggregate(rows, want, road)) == {("NEW", 84): [800000000]}
    assert same_name("삼각아파트C동", "삼각아파트") and not same_name("신동아", "강동헤리티지자이")


def _prop_tax():
    s = TMPL.read_text(encoding="utf-8")
    return re.search(r"function propTax\(g, gp\) \{.*?\n\}", s, re.S).group(0)


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_prop_tax_matches_worked_example():
    # 계산나라 예시(2026-12-04 대조): 1세대 1주택 공시가 6억 → 재산세 34.8만 + 지방교육세 6.96만 + 도시지역분 36.96만 = 78.72만
    code = _prop_tax() + "; console.log(JSON.stringify([60000, 30000, 95000].map(x => propTax(x))))"
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout
    six, three, ninefive = __import__("json").loads(out)
    assert round(six, 2) == 78.72
    # 3억: 과표 12,900만 → 3 + 6,900×0.1% = 9.9만 ×1.2 = 11.88 + 도시 18.06 = 29.94
    assert round(three, 2) == 29.94
    # 9.5억(특례 밖): 과표 42,750만 → 57 + 12,750×0.4% = 108 ×1.2 = 129.6 + 도시 59.85 = 189.45
    assert round(ninefive, 2) == 189.45


@pytest.mark.skipif(not shutil.which("node"), reason="node 없음")
def test_prop_tax_base_cap_matches_richgo():
    # 과세표준상한제: 과표 ≤ 작년 공시 × 올해 비율 + 올해 과표 × 5%. 골든센트로 59(리치고 2026 공시 6.0128억, 작년 = 우리 중앙값 비율 512/611)
    # → 과표 24,028만 → 재산세 30.06 + 교육세 6.01 + 도시 33.64 = 69.71만, 리치고 69.67만(2026-12-05)
    code = _prop_tax() + "; console.log(JSON.stringify([propTax(60128, 60128 * 51200 / 61100), propTax(60000, 60000), propTax(60000, null)]))"
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout
    capped, flat, none = __import__("json").loads(out)
    assert abs(capped - 69.67) < 0.1
    assert round(flat, 2) == round(none, 2) == 78.72   # 작년과 같으면(또는 신축) 상한이 안 걸림
