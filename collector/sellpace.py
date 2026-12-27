"""동네 환금성: 최근 1년에 100집 중 몇 집이 팔렸나 (2026-12-27 사용자, 시장 → 환금성).

📖 "하락장에 거래가 많았던 단지 = 환금성이 좋다" p.138~142, ▶ V4. 단지 값(C3)을 동네(생활권)로 넓혀 시간 흐름으로 본다.
- 값 = 최근 12개월 중개 거래(해제 제외) ÷ 같은 기간 세대수(달마다 더해 12로 나눔) × 100
- 🔧 그 달에 입주 36개월이 지난 단지만 센다(collector/liquidity.py SETTLE_MONTHS 와 같은 이유: 입주 초기엔 거래가 적음)
- 🔧 세대수가 1,500 미만이면 그 시점 값을 비운다. 마지막 달 = 지지난 달(신고 기한 30일)
- 한계: 2021-10 이전 거래에는 직거래 구분이 없어 그때 값이 조금 높다
"""

from __future__ import annotations

from collector.liquidity import SETTLE_MONTHS

START = "202001"     # 보관 파일 시작
MIN_HH = 1500        # 🔧 이보다 작은 동네는 거래 몇 건에 값이 흔들림
MIN_CX_HH = 100      # 단지 목록에 넣는 최소 세대수
STEP = 2             # 두 달 간격으로 싣는다(파일 크기)


def shift(ym: str, k: int) -> str:
    n = int(ym[:4]) * 12 + int(ym[4:]) - 1 + k
    return f"{n // 12}{n % 12 + 1:02d}"


def build(cx: dict[str, tuple[int, str | None, str]], sold: dict[str, dict[str, int]], names: dict[str, str], end: str) -> dict:
    """cx = {단지: (세대수, 사용승인 YYYYMM, 생활권)}, sold = {단지: {YYYYMM: 건수}} →
    {'m': [달], 'z': {생활권: [이름, 세대수, [값]]}, 'c': {단지: [1년 건수, 세대수, 생활권(, 1 = 입주 3년 안 됨)]}}"""
    months = [START]
    while months[-1] < end:
        months.append(shift(months[-1], 1))
    pos = {m: i for i, m in enumerate(months)}
    n = len(months)
    num: dict[str, list[int]] = {}
    den: dict[str, list[int]] = {}
    for s, (hh, used, z) in cx.items():
        if not used:
            continue
        a, b = num.setdefault(z, [0] * n), den.setdefault(z, [0] * n)
        first = shift(used, SETTLE_MONTHS)
        lo = pos.get(first, 0 if first < START else n)
        for i in range(lo, n):
            b[i] += hh
        for m, k in sold.get(s, {}).items():
            if pos.get(m, -1) >= lo:
                a[pos[m]] += k
    idx = list(range(n - 1, 10, -STEP))[::-1]
    out: dict = {"m": [months[i] for i in idx], "z": {}, "c": {}}
    if not idx:
        return out
    for z in sorted(num):
        v = []
        for i in idx:
            h = sum(den[z][i - 11:i + 1])
            v.append(round(sum(num[z][i - 11:i + 1]) / h * 1200, 2) if h >= 12 * MIN_HH else None)
        if v[-1] is not None:
            out["z"][z] = [names.get(z) or z, den[z][-1], v]
    year = months[-12:]
    for s in sorted(cx):
        hh, used, z = cx[s]
        if hh >= MIN_CX_HH and z in out["z"]:
            row = [sum(sold.get(s, {}).get(m, 0) for m in year), hh, z]
            out["c"][s] = row + ([1] if not used or used > shift(year[0], -SETTLE_MONTHS) else [])
    return out
