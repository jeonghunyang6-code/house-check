"""같은 단지·같은 평형·같은 층인데 라인(동·호 끝자리)마다 공시가격이 얼마나 다른가 (2026-12-26 사용자 '라인 차이 시안').

자료: 국토교통부 주택 공시가격 정보(공공데이터포털 3073746, 집 한 채마다 동명·호명·전용면적·공시가격). 한강 물가 🔧 500m 안 단지만 쓴다:
  500m 안에서는 8% 넘게 벌어진 단지가 164곳 중 23곳, 500m~1.5km 는 327곳 중 9곳(2026-12-26 시험). 실거래도 같은 방향(43단지 914건, 공시 10% 차이당 약 9%).
한계: 조망만이 아니라 향·역·학교·도로도 섞인다 → 화면에는 '한강뷰'라고 쓰지 않는다. 라인 8개 미만이거나 10층이 안 되면 못 본다.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from statistics import median

HIGH = 10        # 🔧 이 층부터 비교(저층은 층 차이가 큼)
MIN_LINES = 8    # 🔧 같은 평형 라인이 이만큼은 있어야 비교
JOIN = 0.04      # 🔧 공시가 4% 안은 한 묶음으로 보여 줌
GROUPS = {59: (57, 62), 84: (82, 86)}   # 화면 평형 → 전용면적 범위(계획 탭 공시가격과 같음)


def unit(dong: str, ho: str, area: str, won10k: int) -> tuple[str, int, int, float, int] | None:
    """(동, 층, 호 끝 두 자리, 전용면적, 만원). 호수를 못 읽으면 None."""
    m = re.search(r"(\d{3,4})$", (ho or "").strip())
    if not m or won10k <= 0:
        return None
    n = int(m[1])
    return re.sub(r"^제|동$|\s", "", dong or ""), n // 100, n % 100, round(float(area), 3), won10k


def _pct(v: list[float], q: float) -> float:
    v = sorted(v)
    i = (len(v) - 1) * q
    a = math.floor(i)
    return v[a] + (v[min(a + 1, len(v) - 1)] - v[a]) * (i - a)


def compare(units: list[tuple]) -> tuple[float, dict] | None:
    """한 평형(같은 전용면적)의 (벌어진 정도, {층: {라인: 만원}}). 같은 층 중앙값 대비 라인별 중앙값의 상위 5% − 하위 20%."""
    fl: dict[int, dict] = defaultdict(dict)
    for d, f, l, _, p in units:
        if f >= HIGH:
            fl[f][(d, l)] = p
    dev = defaultdict(list)
    for f, L in fl.items():
        if len(L) >= MIN_LINES:
            m = median(L.values())
            for k, p in L.items():
                dev[k].append(math.log(p / m))
    v = [median(x) for x in dev.values() if len(x) >= 3]
    if len(v) < MIN_LINES:
        return None
    return _pct(v, .95) - _pct(v, .2), fl


def _runs(v: list[int]) -> str:
    out, i = [], 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[j + 1] == v[j] + 1:
            j += 1
        out += [str(v[i])] if j == i else [f"{v[i]}~{v[j]}"] if j - i > 1 else [str(v[i]), str(v[j])]
        i = j + 1
    return "·".join(out)


def label(lines: list[tuple[str, int]]) -> str:
    """[('110', 3), ('110', 4), ('111', 3), ('111', 4)] → '110·111동 3·4호'"""
    by = defaultdict(list)
    for d, l in sorted(lines):
        by[d].append(l)
    same = defaultdict(list)
    for d, L in by.items():
        same[tuple(L)].append(d)
    out = []
    for L, ds in same.items():
        ds = _runs(sorted(int(d) for d in ds)) if all(d.isdigit() for d in ds) else "·".join(sorted(ds))
        out.append(f"{ds}동 {_runs(list(L))}호")
    return ", ".join(out)


def summary(units: list[tuple]) -> dict[int, list]:
    """화면용 {59|84: [전용면적, 벌어진 정도 %, 비교한 층, [[라인 이름, 공시가 만원], … 비싼 순]]}."""
    out = {}
    for ag, (lo, hi) in GROUPS.items():
        by = defaultdict(list)
        for u in units:
            if lo <= u[3] <= hi + 1:
                by[u[3]].append(u)
        got = [(len(U), a, r) for a, U in by.items() if (r := compare(U))]
        if not got:
            continue
        _, a, (sp, fl) = max(got, key=lambda x: x[0])
        most = Counter({f: len(L) for f, L in fl.items()})
        f = max(f for f, n in most.items() if n == max(most.values()))   # 라인이 가장 많이 있는 층 가운데 높은 층
        g: list[list] = []
        for k, p in sorted(fl[f].items(), key=lambda t: -t[1]):
            if g and p >= g[-1][0][1] * (1 - JOIN):
                g[-1].append((k, p))
            else:
                g.append([(k, p)])
        out[ag] = [a, round(sp * 100), f, [[label([k for k, _ in x]), round(median(p for _, p in x))] for x in g]]
    return out
