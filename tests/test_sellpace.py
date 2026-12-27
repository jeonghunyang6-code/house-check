from collector.sellpace import build, shift


def test_shift():
    assert shift("202001", -36) == "201701" and shift("202012", 1) == "202101"


def test_rate_new_complex_and_small_zone():
    cx = {"a": (2000, "201001", "Z1"), "new": (1000, "202501", "Z1"), "tiny": (500, "200001", "Z2"), "nodate": (300, None, "Z1")}
    sold = {"a": {"202511": 10, "202610": 30, "202510": 99}, "new": {"202609": 50}}
    r = build(cx, sold, {"Z1": "가동"}, "202610")
    assert r["m"][-1] == "202610" and r["m"][0] >= "202012"
    assert r["z"]["Z1"][0] == "가동" and r["z"]["Z1"][1] == 2000
    assert r["z"]["Z1"][2][-1] == 2.0            # 40건 ÷ 2,000세대, 새 단지 50건과 1년 밖 99건은 빠짐
    assert "Z2" not in r["z"] and "tiny" not in r["c"]   # 1,500세대 미만 동네
    assert r["c"]["a"] == [40, 2000, "Z1"] and r["c"]["new"] == [50, 1000, "Z1", 1] and r["c"]["nodate"][3] == 1
