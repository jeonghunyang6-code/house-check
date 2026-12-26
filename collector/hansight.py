"""한강 시야 추정(2026-12-26 사용자 '한강뷰 시안'): 동마다 '몇 층부터 한강 물이 보이나'를 계산으로 추정.

방법: 동 한가운데에서 사방(🔧 4도 간격)으로 선을 긋고, 그 선이 한강 물에 닿으면 물까지 사이의 건물·언덕 꼭대기를 넘는 가장 낮은 눈높이를 구한다.
  눈높이 z 에서 거리 D 의 물(높이 w)을 볼 때 거리 d 의 장애물(높이 t)을 넘으려면 z ≥ w + (t − w) / (1 − d/D).
  물이 보이는 방향이 합쳐서 🔧 12도 이상인 가장 낮은 층 = 그 동의 '보이기 시작하는 층'.
자료: 건물 모양 = OpenStreetMap(아파트 + 10층 이상 건물, ODbL), 동별 층수·높이 = 건축물대장(complex_dong), 땅 높이 = Terrain Tiles(SRTM 등, 약 30m 간격).
한계: 거실 방향·호수 위치·나무·10층 미만 건물은 모름. 땅 높이 오차 약 ±10m → 2~4층 차이. 화면에는 늘 '추정'.
"""

from __future__ import annotations

import io
import json
import math
import re
import urllib.request

import numpy as np

from collector.hanbank import BBOX, KX, KY, xy

STEP = 4          # 🔧 도
MIN_DEG = 12      # 🔧 도: 이만큼은 보여야 '보임'
FAR = 3000        # 🔧 m: 물까지 이보다 멀면 안 봄
INTO = 0.7        # 🔧 강 폭의 이만큼 건너편 물까지 보이면 '보임'
ASSIGN = 450      # 🔧 m: 건물 → 단지(가장 가까운 단지 중심)
FLOOR_M = 2.85    # 층 높이(건축물대장 높이가 없을 때)
EYE = 1.5
Z = 13            # 땅 높이 타일 배율(약 15m/칸)
DEM_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"


def need_eye(t: float, w: float, d: float, dist: float) -> float:
    """거리 d 의 장애물 꼭대기 t 를 넘어 거리 dist 의 물(높이 w)을 보려면 필요한 눈높이."""
    return w + (t - w) / (1 - d / dist) if t > w else w


def first_floor(eyes: list[float], ground: float, floors: int, floor_m: float, step: float = STEP, min_deg: float = MIN_DEG) -> int | None:
    """방향마다 필요한 눈높이 → min_deg 이상 보이는 가장 낮은 층(없으면 None)."""
    k = math.ceil(min_deg / step)
    e = sorted(eyes)
    if len(e) < k:
        return None
    f = max(1, math.ceil((e[k - 1] - ground - EYE) / floor_m) + 1)
    return f if f <= floors else None


FAR_VIEW = 1000   # 🔧 m: 이보다 멀면 '멀리'


def grade(share: float) -> str:
    """단지 전체 층 가운데 보이는 층 비율 → 화면 말. 🔧"""
    return "많음" if share >= 0.4 else "고층 일부" if share >= 0.15 else "맨 위 몇 층" if share >= 0.02 else "거의 없음"


def pack(v: dict, bank_m: int | None) -> list:
    """화면용: [말, 멀리 1/0, 대장 동 수, 단지 중심 기준 1/0, [[동|'', 층수, 보이는 층|0]…]]. 동의 절반도 못 맞췄으면 '자료 부족'."""
    one = any(x[0] == "단지 중심" for x in v["dongs"])
    far = int((bank_m or 0) > FAR_VIEW)
    g = v["grade"]
    if not v["of"] or (not one and len(v["dongs"]) < v["of"] / 2):
        g = "자료 부족"
    elif g == "많음" and (far or one):
        g = "고층 일부"
    d = [["" if one else (x[0] or ""), x[1], x[2] or 0] for x in sorted(v["dongs"], key=lambda x: -(x[1] - x[2] + 1 if x[2] else 0))]
    return [g, far, v["of"], int(one), d]


def dong_no(name: str | None) -> str | None:
    m = re.search(r"(\d{2,4})\s*동?\s*$", name or "")
    return m.group(1) if m else None


# ---- 땅 높이 ----
def tile(la: float, lo: float) -> tuple[float, float]:
    n = 2 ** Z
    return (lo + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(la))) / math.pi) / 2 * n


class Ground:
    def __init__(self, raw: np.ndarray, x0: int, y0: int):
        self.raw, self.x0, self.y0 = raw, x0, y0
        o = _filt(_filt(raw, 7, np.min), 7, np.max)      # 약 100m 열림: 건물 혹은 지우고 언덕은 남김
        self.bare = np.minimum(o, raw)

    @classmethod
    def load(cls):
        from concurrent.futures import ThreadPoolExecutor

        from PIL import Image
        ax, ay = tile(BBOX[2], BBOX[1])
        bx, by = tile(BBOX[0], BBOX[3])
        X, Y = range(int(ax), int(bx) + 1), range(int(ay), int(by) + 1)
        raw = np.zeros((len(Y) * 256, len(X) * 256), np.float32)

        def get(p):
            with urllib.request.urlopen(DEM_URL.format(z=Z, x=p[0], y=p[1]), timeout=60) as r:
                a = np.asarray(Image.open(io.BytesIO(r.read())).convert("RGB")).astype(np.float32)
            return p, a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
        with ThreadPoolExecutor(8) as ex:
            for (x, y), a in ex.map(get, [(x, y) for x in X for y in Y]):
                raw[(y - Y[0]) * 256:(y - Y[0] + 1) * 256, (x - X[0]) * 256:(x - X[0] + 1) * 256] = a
        return cls(np.clip(raw, 0, None), X[0], Y[0])

    def ij(self, x, y):
        """평면 m 좌표(xy) → 배열 칸."""
        lo, la = np.asarray(x) / KX, np.asarray(y) / KY
        n = 2 ** Z
        tx = (lo + 180) / 360 * n
        ty = (1 - np.arcsinh(np.tan(np.radians(la))) / math.pi) / 2 * n
        return (np.clip(((ty - self.y0) * 256).astype(int), 0, self.raw.shape[0] - 1),
                np.clip(((tx - self.x0) * 256).astype(int), 0, self.raw.shape[1] - 1))


def _filt(a, r, f):
    from numpy.lib.stride_tricks import sliding_window_view as W
    for ax in (0, 1):
        p = [(0, 0), (0, 0)]
        p[ax] = (r, r)
        a = f(W(np.pad(a, p, mode="edge"), 2 * r + 1, axis=ax), axis=-1)
    return a


# ---- 계산 ----
def run(complexes: list[dict], dongs: dict[str, list], segs, blds: list[dict], ground: Ground) -> dict[str, dict]:
    """complexes: {apt_seq, apt_name, lat, lng, tf(최고층)}. dongs: apt_seq → [(동, 층, 높이)]. blds: {t: 태그, g: [[위도, 경도]…]}.
    → {apt_seq: {share, floor, n, dongs: [(동 이름|None, 층수, 보이는 층|None, 위도, 경도)]}}"""
    import shapely
    from shapely import STRtree

    lines = shapely.linestrings(np.array(segs))
    ltree = STRtree(lines)
    polys, tags = [], []
    for b in blds:
        if len(b["g"]) >= 4:
            p = shapely.make_valid(shapely.polygons([xy(la, lo) for la, lo in b["g"]]))
            if p.area >= 60:
                polys.append(p)
                tags.append(b["t"])
    polys = np.array(polys)
    cen = shapely.get_coordinates(shapely.centroid(polys))
    # 건물 → 단지·높이. 붙어 있는 단지끼리 안 섞이게 동 번호(+층수)로 맞춘다. 대장이 있는데 번호도 층수도 안 맞으면 그 단지 건물로 안 봄(장애물로만)
    cp = np.array([xy(float(c["lat"]), float(c["lng"])) for c in complexes])
    ctree = STRtree(shapely.points(cp))
    info = [_dongs(dongs.get(c["apt_seq"], [])) for c in complexes]
    near_c: dict[int, list] = {}
    q, dd0 = ctree.query_nearest(shapely.points(cen), max_distance=ASSIGN, return_distance=True, all_matches=False)
    first = dict(zip(q[0].tolist(), q[1].tolist()))
    for i, c in zip(*ctree.query(shapely.buffer(shapely.points(cen), ASSIGN), predicate="intersects").tolist()):
        near_c.setdefault(i, []).append((math.hypot(*(cen[i] - cp[c])), c))
    owner = np.full(len(polys), -1)
    fl, hm, lab = np.zeros(len(polys), int), np.zeros(len(polys)), [None] * len(polys)
    for i, tg in enumerate(tags):
        lv = tg.get("building:levels") or ""
        lv = int(lv) if re.fullmatch(r"\d+", lv) and int(lv) > 2 else 0
        fl[i], hm[i] = lv or 15, (lv or 15) * FLOOR_M + 3
        if tg.get("building") != "apartments":
            continue
        no = dong_no(tg.get("name")) or dong_no(tg.get("addr:housenumber")) or dong_no(tg.get("ref"))
        lab[i] = no
        cand = [(abs(info[c][no][0] - lv) > 2 if lv else False, d, c) for d, c in near_c.get(i, []) if no and no in info[c]]
        if cand:
            _, _, c = min(cand)
            owner[i], (fl[i], hm[i]) = c, info[c][no]
            continue
        c = first.get(i)
        if c is None:
            continue
        L = sorted(info[c].values())
        if not L:
            owner[i] = c
            if not lv:
                fl[i] = int(complexes[c].get("tf") or 15)
                hm[i] = fl[i] * FLOOR_M + 3
        elif not no:
            m = [x for x in L if lv and abs(x[0] - lv) <= 2]
            if m or not lv:
                owner[i] = c
                fl[i], hm[i] = m[0] if m else L[len(L) // 2]
    # 건물 모양이 없는 새 단지(3동 이하): 단지 중심에 30m 네모 하나로 세움(앞을 가리는 것도 계산). 큰 단지는 비워 둠 = 자료 부족
    have = set(owner[owner >= 0].tolist())
    add = [c for c in range(len(complexes)) if c not in have and 0 < len(info[c]) <= 3 and max(info[c].values())[0] >= 10]
    if add:
        polys = np.concatenate([polys, shapely.box(cp[add, 0] - 15, cp[add, 1] - 15, cp[add, 0] + 15, cp[add, 1] + 15)])
        cen = np.concatenate([cen, cp[add]])
        top_ = [max(info[c].values()) for c in add]
        owner, fl, hm = np.r_[owner, add], np.r_[fl, [x[0] for x in top_]], np.r_[hm, [x[1] for x in top_]]
        lab += ["단지 중심"] * len(add)
    gi = ground.ij(cen[:, 0], cen[:, 1])
    base = ground.bare[gi]
    top = base + hm
    ptree = STRtree(polys)
    # 건물 가까운 땅은 건물 혹이 섞이므로 지운 값, 먼 땅은 그대로(언덕·숲)
    mask = np.zeros(ground.raw.shape, bool)
    for dx in range(-75, 76, 15):
        for dy in range(-75, 76, 15):
            mask[ground.ij(cen[:, 0] + dx, cen[:, 1] + dy)] = True
    surf = np.where(mask, ground.bare, ground.raw)

    bank = ltree.query_nearest(shapely.points(cen), max_distance=2000, all_matches=False)[0]
    todo = [i for i in bank if owner[i] >= 0]
    ang = np.radians(np.arange(0, 360, STEP))
    out: dict[str, dict] = {}
    for a in range(0, len(todo), 400):
        idx = np.array(todo[a:a + 400])
        o = np.repeat(cen[idx], len(ang), axis=0)
        u = np.tile(np.c_[np.cos(ang), np.sin(ang)], (len(idx), 1))
        rays = shapely.linestrings(np.stack([o, o + u * FAR], axis=1))
        r, s = ltree.query(rays, predicate="intersects")
        hit = shapely.get_coordinates(shapely.point_on_surface(shapely.intersection(rays[r], lines[s])))
        dist = np.hypot(*(hit - o[r]).T)
        cross: dict[int, list[float]] = {}
        for k, x in zip(r.tolist(), dist.tolist()):
            cross.setdefault(k, []).append(x)
        D, near = np.zeros(len(rays)), np.zeros(len(rays))
        for k, v in cross.items():
            v.sort()
            d1 = v[0]
            d2 = next((x for x in v if x > d1 + 40), None)
            if d2 is not None:
                near[k], D[k] = d1, d1 + (d2 - d1) * INTO
        ok = np.nonzero(D)[0]
        if not len(ok):
            for i in idx:
                _add(out, complexes[owner[i]], lab[i], fl[i], None, cen[i])
            continue
        tgt = o[ok] + u[ok] * D[ok][:, None]
        w = np.minimum(ground.bare[ground.ij(tgt[:, 0], tgt[:, 1])], 12.0)
        eye = w.copy()
        # 땅(동에서 60m 밖 ~ 물가)
        for f in np.linspace(0.03, 1.0, 34):
            dd = near[ok] * f
            pt = o[ok] + u[ok] * dd[:, None]
            t = surf[ground.ij(pt[:, 0], pt[:, 1])]
            e = np.where((dd > 60) & (t > w), w + (t - w) / (1 - dd / D[ok]), w)
            eye = np.maximum(eye, e)
        # 건물
        short = shapely.linestrings(np.stack([o[ok], o[ok] + u[ok] * near[ok][:, None]], axis=1))
        r, s = ptree.query(short, predicate="intersects")
        keep = s != np.repeat(idx, len(ang))[ok][r]
        r, s = r[keep], s[keep]
        dd = shapely.distance(shapely.points(o[ok][r]), shapely.intersection(short[r], polys[s]))
        t = top[s]
        good = dd > 3                                     # 붙어 있는(겹친) 건물 조각은 뺌
        e = np.where(t > w[r], w[r] + (t - w[r]) / (1 - np.minimum(dd / D[ok][r], 0.99)), w[r])
        np.maximum.at(eye, r[good], e[good])
        who = np.repeat(np.arange(len(idx)), len(ang))[ok]
        for n, i in enumerate(idx):
            f = first_floor(eye[who == n].tolist(), float(base[i]), int(fl[i]), float((hm[i] - 3) / max(fl[i], 1)))
            _add(out, complexes[owner[i]], lab[i], fl[i], f, cen[i])
    size = {c["apt_seq"]: len(info[i]) for i, c in enumerate(complexes)}
    for s_, v in out.items():
        v["of"] = size[s_]                                # 대장 동 수(0 = 대장 없음)
        F = sum(x[1] for x in v["dongs"])
        v["share"] = sum(x[1] - x[2] + 1 for x in v["dongs"] if x[2]) / F if F else 0
        v["n"] = sum(1 for x in v["dongs"] if x[2])
        v["floor"] = min((x[2] for x in v["dongs"] if x[2]), default=None)
        v["grade"] = grade(v["share"])
    return out


def _dongs(L) -> dict[str, tuple[int, float]]:
    """대장 동 목록 → {동 번호: (층, 높이)}. 3층 이하(상가·경비실)는 뺌. 번호가 없으면 이름 그대로."""
    out = {}
    for d, f, h in L:
        if f and f > 3:
            out[re.sub(r"\D", "", str(d)) or str(d)] = (int(f), float(h or f * FLOOR_M + 3))
    return out


def _add(out, c, lab, fl, f, p):
    out.setdefault(c["apt_seq"], {"name": c["apt_name"], "dongs": []})["dongs"].append(
        (lab, int(fl), f, round(p[1] / KY, 5), round(p[0] / KX, 5)))
