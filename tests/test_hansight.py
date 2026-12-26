"""한강 시야 추정(collector/hansight.py): 가짜 강·건물로 층 계산."""
import numpy as np
import pytest

from collector import hansight as V
from collector.hanbank import KX, KY


def test_need_eye():
    assert V.need_eye(50, 0, 500, 1000) == 100      # 가운데 50m 건물이면 100m 는 돼야 바닥 물이 보임
    assert V.need_eye(5, 10, 500, 1000) == 10


def test_first_floor():
    assert V.first_floor([31.5] * 3, 0, 30, 3.0) == 11
    assert V.first_floor([31.5] * 2, 0, 30, 3.0) is None      # 8도뿐
    assert V.first_floor([200] * 9, 0, 30, 3.0) is None
    assert V.first_floor([-5] * 9, 0, 30, 3.0) == 1


def test_dong_no():
    assert V.dong_no("그라시움 101동") == "101" and V.dong_no("2801") == "2801" and V.dong_no("관리동") is None


def _run(blds, floors=30):
    pytest.importorskip("shapely")
    la0, lo0 = 37.55, 127.0
    x0, y0 = lo0 * KX, la0 * KY
    segs = [((x0 - 3000, y0 + 500), (x0 + 3000, y0 + 500)), ((x0 - 3000, y0 + 1500), (x0 + 3000, y0 + 1500))]   # 북쪽 500~1500m 강
    ax, ay = V.tile(37.70, 126.60)
    bx, by = V.tile(37.40, 127.35)
    g = V.Ground(np.full(((int(by) - int(ay) + 1) * 256, (int(bx) - int(ax) + 1) * 256), 5, np.float32), int(ax), int(ay))

    def box(dx, dy, w=60, h=15, name=None, lv=None):
        P = [(dx - w, dy - h), (dx + w, dy - h), (dx + w, dy + h), (dx - w, dy + h), (dx - w, dy - h)]
        return {"t": {"building": "apartments", **({"name": name} if name else {}), **({"building:levels": lv} if lv else {})},
                "g": [[la0 + y / KY, lo0 + x / KX] for x, y in P]}
    cx = [{"apt_seq": "A", "apt_name": "가", "lat": la0, "lng": lo0, "tf": floors}]
    return V.run(cx, {"A": [("101", floors, floors * 2.85 + 3)]}, segs, [box(0, 0, name="101동")] + [box(*b) for b in blds], g)["A"]


def test_open_and_blocked():
    a = _run([])
    assert a["floor"] == 1 and a["grade"] == "많음"
    # 앞에 넓고 낮은 건물 → 그 위층부터, 아주 높고 넓은 건물 → 안 보임
    lo = [d for d in _run([(0, 60, 1500, 10, None, "10")])["dongs"] if d[0] == "101"][0]
    assert lo[2] and 10 <= lo[2] <= 14
    hi = [d for d in _run([(0, 60, 1500, 10, None, "49")])["dongs"] if d[0] == "101"][0]
    assert hi[2] is None


def test_neighbor_dong_numbers_and_missing_shape():
    """붙어 있는 두 단지: 동 번호로 나눔. 건물 모양이 없는 새 단지는 단지 중심에 세움."""
    pytest.importorskip("shapely")
    assert V._dongs([("101동", 20, "60"), ("상가", 2, 8)]) == {"101": (20, 60.0)}


def test_pack():
    v = {"grade": "많음", "of": 4, "dongs": [("101", 20, None), ("102", 20, 5), (None, 20, 18)]}
    assert V.pack(v, 300) == ["많음", 0, 4, 0, [["102", 20, 5], ["", 20, 18], ["101", 20, 0]]]
    assert V.pack(v, 1500)[:2] == ["고층 일부", 1]
    assert V.pack({**v, "of": 9}, 300)[0] == "자료 부족" and V.pack({**v, "of": 0}, 300)[0] == "자료 부족"
