"""collector/flow.py: 흐름 칸(동네별 대장권·금액대 3달) 계산."""
from datetime import date

from collector import flow as F


def test_windows():
    w = F.windows(date(2026, 11, 28))
    assert w == {"n": ["202609", "202610", "202611"], "p": ["202606", "202607", "202608"], "y": ["202509", "202510", "202511"]}
    assert F.windows(date(2027, 1, 5))["p"] == ["202608", "202609", "202610"]


def _r(seq, m, p, area=84.9):
    return {"apt_seq": seq, "area_m2": str(area), "area_group": int(area), "contract_month": m, "price_10k": p}


def test_lead_rows_group_and_ratio():
    t = date(2026, 11, 28)
    # 고덕 묶음: 그라시움(비쌈)·아르테온(쌈). 지금 창에 싼 단지 거래만 있어도 변화는 단지별 비율이라 가격대가 섞이지 않는다
    rows = [_r("11740-4628", "202607", 250000), _r("11740-4628", "202608", 250000),
            _r("11740-4692", "202607", 230000), _r("11740-4692", "202610", 234600),
            _r("11740-4692", "202610", 1, area=59.9)]   # 다른 면적군은 뺀다
    g = {x[0]: x for x in F.lead_rows(rows, t)}["고덕"]
    assert g[4] == [250000, 3] and g[5] == [234600, 1]
    assert g[6] == 2.0                                   # 234600 ÷ 230000 − 1 (합친 중앙값이면 250000 → 234600 = −6.2% 로 틀림)
    assert g[7] == "강동" and g[9] == 84
    # 압구정은 평당(면적 섞임)
    a = {x[0]: x for x in F.lead_rows([_r("11680-416", "202610", 400000, area=110.0)], t)}["압구정"]
    assert a[2] is True and a[5] == [round(400000 / 110 * 3.3058), 1]


def test_band_rows_prior_window_band():
    t = date(2026, 11, 28)
    rows = []
    for i in range(3):   # 3달 전 13억대 단지 3곳, 지금 +2%
        s = f"11000-{i}"
        rows += [_r(s, "202607", 130000), _r(s, "202608", 130000), _r(s, "202610", 132600), _r(s, "202611", 132600)]
    rows += [_r("11000-9", "202607", 260000), _r("11000-9", "202608", 260000), _r("11000-9", "202610", 240000), _r("11000-9", "202611", 240000)]
    b = {x["band"]: x for x in F.band_rows(rows, t)}
    assert b["12~15억"]["c3"] == 2.0 and b["12~15억"]["n3"] == 3
    assert b["25~30억"]["c3"] is None and b["25~30억"]["n3"] == 1   # 3곳 미만이면 값 없음(24억으로 떨어졌어도 3달 전 구간에 남음)
