"""시장 탭 '흐름' 칸(2026-11-29 사용자 승인): 동네별 대장권 3달 흐름과 시나리오 신호용 금액대 3달 변화.

- 동네별 대장권: 대장과 비슷한 가격의 이웃 대단지를 묶어(사용자와 함께 고른 고정 목록) 거래 수를 늘린다.
  값 = 묶음 거래를 합친 중앙값(1년 전 / 3달 전 / 지금, 각 3개월 창), 변화 = 단지마다 '지금 창 거래 ÷ 그 단지 3달 전 중앙값'의 중앙값
  (단지 구성이 창마다 달라도 가격대 차이가 섞이지 않게). 압구정은 면적이 섞여 평당가.
- 금액대 3달(서울 84㎡): 구간은 3달 전 창 중앙값으로 나눠(떨어진 단지가 아래 구간으로 빠지는 왜곡 방지), 단지별 변화의 중앙값(두 창 각 2건+, 구간 단지 3곳+).
창: 이번 달을 포함한 최근 3개월 = 지금, 그 앞 3개월 = 3달 전, 12개월 앞 3개월 = 1년 전. 중개·비해제·1층 제외(기준 시세와 같은 규칙)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from statistics import median

# [동네, 표시 이름, 평당?, 구, 면적군(0 = 평당 전체), 단지들]. lead_rows 결과 끝에 단지별 3개월 이동 중앙값(_roll)·묶음 3개월 이동 중앙값 13개월(그래프)
GROUPS = [
    ["압구정", "현대 1~14차", True, "강남", 0, [f"11680-{n}" for n in range(415, 429)]],
    ["대치", "은마 (재건축)", False, "강남", 84, ["11680-218"]],
    ["반포", "원베일리 외 3곳", False, "서초", 84, ["11650-5126", "11650-4440", "11650-3559", "11650-3500"]],
    ["잠실", "엘스·리센츠·트리지움", False, "송파", 84, ["11710-6346", "11710-6249", "11710-6028"]],
    ["가락", "헬리오시티", False, "송파", 84, ["11710-8865"]],
    ["위례", "위례24단지 외 1곳", False, "송파", 84, ["11710-7441", "41131-1520"]],
    ["이촌", "한가람·강촌", False, "용산", 59, ["11170-66", "11170-35"]],
    ["옥수", "옥수리버젠 외 2", False, "성동", 59, ["11200-2980", "11200-3114", "11200-3161"]],
    ["마포", "마래푸 외 2", False, "마포", 59, ["11440-5407", "11440-5406", "11440-5408", "11440-5410", "11440-5977", "11440-5458"]],
    ["흑석", "리버파크자이 외 2", False, "동작", 59, ["11590-5152", "11590-4876", "11590-4875"]],
    ["둔촌", "올림픽파크포레온", False, "강동", 84, ["11740-5273"]],
    ["명일", "래미안힐스테이트고덕 외 1", False, "강동", 84, ["11740-4214", "11740-2894"]],
    ["고덕", "그라시움·아르테온", False, "강동", 84, ["11740-4628", "11740-4692"]],
    ["미사", "미사강변푸르지오 외 2", False, "하남", 84, ["41450-317", "41450-338", "41450-394"]],
]
BANDS = [(300000, "30억+"), (250000, "25~30억"), (200000, "20~25억"), (150000, "15~20억"), (120000, "12~15억"), (90000, "9~12억")]


def _shift(ym: tuple[int, int], k: int) -> str:
    y, m = ym[0], ym[1] - k
    while m < 1:
        y, m = y - 1, m + 12
    return f"{y}{m:02d}"


def windows(today: date) -> dict[str, list[str]]:
    """계약월 창: n = 이번 달 포함 최근 3개월, p = 그 앞 3개월, y = 1년 전 같은 3개월."""
    ym = (today.year, today.month)
    return {"n": [_shift(ym, k) for k in (2, 1, 0)], "p": [_shift(ym, k) for k in (5, 4, 3)], "y": [_shift(ym, k) for k in (14, 13, 12)]}


def _win(month: str, w: dict[str, list[str]]) -> str | None:
    return next((k for k, ms in w.items() if month in ms), None)


def lead_rows(rows: list[dict], today: date) -> list[list]:
    """rows: deals(apt_seq, area_m2, area_group, contract_month, price_10k), 중개·비해제·1층 제외로 이미 거른 것."""
    w = windows(today)
    ym = (today.year, today.month)
    ms13 = [_shift(ym, k) for k in range(14, -1, -1)]   # M-14..M → 묶음 3개월 이동 중앙값 M-12..M(카드 그래프, 첫 점 = 1년 전 창)
    out = []
    for dong, label, ppy, gu, ag, seqs in GROUPS:
        ss = set(seqs)
        W: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
        M: dict[str, list[float]] = defaultdict(list)
        for r in rows:
            if r["apt_seq"] not in ss or (ag and int(r["area_group"]) != ag):
                continue
            k = _win(r["contract_month"], w)
            if k:
                p = int(r["price_10k"])
                W[r["apt_seq"]][k].append(p / float(r["area_m2"]) * 3.3058 if ppy else p)
            if r["contract_month"] in ms13:
                M[r["contract_month"]].append(int(r["price_10k"]) / float(r["area_m2"]) * 3.3058 if ppy else int(r["price_10k"]))
        ser = [[m, round(median(v)), len(v)] for i, m in enumerate(ms13[2:], 2) if (v := [p for q in ms13[i - 2:i + 1] for p in M.get(q, [])])]
        pool = {k: [p for s in W for p in W[s][k]] for k in "ypn"}
        ratios = [p / median(W[s]["p"]) for s in W if W[s]["p"] for p in W[s]["n"]]
        chg = round((median(ratios) - 1) * 100, 1) if ratios else None
        out.append([dong, label, ppy, *[[round(median(pool[k])), len(pool[k])] if pool[k] else None for k in "ypn"], chg, gu, seqs, ag or 84,
                    _roll(rows, ss, ag, ppy, today), ser])
    return out


def _roll(rows: list[dict], ss: set[str], ag: int, ppy: bool, today: date) -> dict[str, list[list]]:
    """단지별 3개월 이동 중앙값(그 달 포함 앞 2달), 최근 6개월: {단지: [[YYYYMM, 중앙값, 건수]]}. 호가와 실거래 갭을 저장한 날 기준으로 보려고(2026-11-30)."""
    ym = (today.year, today.month)
    ms = [_shift(ym, k) for k in range(7, -1, -1)]   # M-7..M
    by: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["apt_seq"] in ss and (not ag or int(r["area_group"]) == ag) and r["contract_month"] in ms:
            p = int(r["price_10k"])
            by[r["apt_seq"]][r["contract_month"]].append(p / float(r["area_m2"]) * 3.3058 if ppy else p)
    out = {}
    for s, d in by.items():
        v = []
        for i in range(2, len(ms)):
            xs = [p for m in ms[i - 2:i + 1] for p in d.get(m, [])]
            if xs:
                v.append([ms[i], round(median(xs)), len(xs)])
        if v:
            out[s] = v
    return out


def band_rows(rows: list[dict], today: date) -> list[dict]:
    """서울 84㎡ 금액대 3달 변화. rows: deals(apt_seq, contract_month, price_10k), 서울·84㎡·중개·비해제·1층 제외."""
    w = windows(today)
    W: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        k = _win(r["contract_month"], w)
        if k in ("n", "p"):
            W[r["apt_seq"]][k].append(int(r["price_10k"]))
    B: dict[str, list[float]] = defaultdict(list)
    for s, d in W.items():
        if len(d["n"]) >= 2 and len(d["p"]) >= 2:
            base = median(d["p"])
            lab = next((lb for lo, lb in BANDS if base >= lo), None)
            if lab:
                B[lab].append((median(d["n"]) / base - 1) * 100)
    return [{"scope": "서울", "band": lab, "c3": round(median(B[lab]), 1) if len(B[lab]) >= 3 else None, "n3": len(B[lab])} for _, lab in BANDS]
