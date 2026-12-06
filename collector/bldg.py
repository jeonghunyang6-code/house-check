"""H5 재건축 사업성 재료: 건축물대장 (국토교통부 건축HUB 건축물대장정보, 2026-10-19 활용 승인·실제 응답 확인).
📖 재건축 사업성 = 용적률 낮고 대지지분 크고 분양가 높고 일반분양 많을수록 p.374~397.

- 총괄표제부(getBrRecapTitleInfo): 단지 전체. platArea 대지면적, vlRat 용적률, vlRatEstmTotArea 용적률 산정용 연면적, hhldCnt 세대수
- 총괄표제부가 없으면(동 하나짜리 등) 표제부(getBrTitleInfo) 공동주택 동을 합친다
- 오래된 단지는 대지면적·용적률이 0 으로 비어 있는 경우가 많다(2026-10-19 2000년 이전 표본: 총괄표제부 22곳 중 9곳, 은마도 0).
  대지면적이 있으면 용적률 = 산정용 연면적 ÷ 대지면적 으로 계산해 둔다(vl_rat_calc). 대지지분(세대당 대지면적) = 대지면적 ÷ 세대수
"""

from __future__ import annotations

import re

from collector.kapt import _get_json

RECAP_URL = "https://apis.data.go.kr/1613000/BldRgstHubService/getBrRecapTitleInfo"
TITLE_URL = "https://apis.data.go.kr/1613000/BldRgstHubService/getBrTitleInfo"
ATCH_URL = "https://apis.data.go.kr/1613000/BldRgstHubService/getBrAtchJibunInfo"


def params(bjd_code: str, jibun: str) -> dict | None:
    """법정동 코드 10자리 + 지번('316', '12-3') → 조회 인자. 산 지번·이상한 지번은 None."""
    main, _, sub = (jibun or "").partition("-")
    if len(bjd_code or "") != 10 or not main.isdigit() or (sub and not sub.isdigit()):
        return None
    return {"sigunguCd": bjd_code[:5], "bjdongCd": bjd_code[5:], "platGbCd": "0", "bun": main.zfill(4), "ji": (sub or "0").zfill(4)}


def _items(j: dict) -> list[dict]:
    b = j["response"]["body"]
    it = (b.get("items") or {}).get("item") if isinstance(b.get("items"), dict) else None
    return (it if isinstance(it, list) else [it]) if it else []


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


VL_MAX = 2000   # 🔧 이보다 큰 용적률은 대장 입력 오류로 보고 버린다(2026-10-19 10만% 넘는 값으로 저장이 멈췄다)


def _row(src: str, plat: float, vl: float, estm: float, tot: float, hh: int, nb: int) -> dict:
    calc = round(estm / plat * 100, 1) if plat > 0 and estm > 0 else None
    vl = vl if 0 < vl <= VL_MAX else 0
    calc = calc if calc is not None and calc <= VL_MAX else None
    return {"src": src, "plat_area": plat or None, "vl_rat": vl or None, "vl_rat_calc": calc, "estm_area": estm or None,
            "tot_area": tot or None, "hhld": hh or None, "main_bld": nb or None,
            "land_per_hh": round(plat / hh, 1) if plat > 0 and hh > 0 else None}


def recap_row(items: list[dict]) -> dict | None:
    """총괄표제부 → 행. 여러 개면 세대수가 가장 많은 것."""
    if not items:
        return None
    x = max(items, key=lambda i: _f(i.get("hhldCnt")))
    return _row("recap", _f(x.get("platArea")), _f(x.get("vlRat")), _f(x.get("vlRatEstmTotArea")), _f(x.get("totArea")),
                int(_f(x.get("hhldCnt"))), int(_f(x.get("mainBldCnt"))))


def title_row(items: list[dict]) -> dict | None:
    """표제부(동별) → 행. 공동주택 동만, 대지면적은 동마다 같은 값이 적히거나 0 이라 가장 큰 값."""
    apt = [i for i in items if "공동주택" in (i.get("mainPurpsCdNm") or "") or _f(i.get("hhldCnt")) > 0]
    if not apt:
        return None
    vl = max(_f(i.get("vlRat")) for i in apt)
    return _row("title", max(_f(i.get("platArea")) for i in apt), vl, sum(_f(i.get("vlRatEstmTotArea")) for i in apt),
                sum(_f(i.get("totArea")) for i in apt), int(sum(_f(i.get("hhldCnt")) for i in apt)), len(apt))


def fetch(bjd_code: str, jibun: str) -> dict:
    p = params(bjd_code, jibun)
    if p is None:
        return {"src": "none"}
    r = recap_row(_items(_get_json(RECAP_URL, {**p, "numOfRows": 10, "pageNo": 1, "_type": "json"})))
    if r is None:
        r = title_row(_items(_get_json(TITLE_URL, {**p, "numOfRows": 100, "pageNo": 1, "_type": "json"})))
    return r or {"src": "none"}


def atch_pnus(items: list[dict]) -> set[str]:
    """부속 지번(동마다 같은 지번이 되풀이된다) → PNU 집합. 2026-10-19 목동신시가지7(목동 925): 164행 → 925-3·926·926-2·927.
    여러 필지에 걸친 단지는 대표 필지만으로는 대지면적이 작게 잡혀 용적률이 높게 나온다 → 이 필지들의 VWorld 면적을 더한다"""
    out = set()
    for x in items:
        sg, bj, gb, bun, ji = (str(x.get(k) or "").strip() for k in ("atchSigunguCd", "atchBjdongCd", "atchPlatGbCd", "atchBun", "atchJi"))
        if len(sg) == 5 and len(bj) == 5 and bun.isdigit() and ji.isdigit() and gb in ("0", "1"):
            out.add(f"{sg}{bj}{'2' if gb == '1' else '1'}{int(bun):04d}{int(ji):04d}")
    return out


def fetch_atch(bjd_code: str, jibun: str) -> set[str] | None:
    """부속 지번 PNU 들 (없으면 빈 집합, 지번을 못 읽으면 None)."""
    p = params(bjd_code, jibun)
    if p is None:
        return None
    out, page = set(), 1
    while True:
        j = _get_json(ATCH_URL, {**p, "numOfRows": 100, "pageNo": page, "_type": "json"})
        items = _items(j)
        out |= atch_pnus(items)
        if page * 100 >= int(j["response"]["body"].get("totalCount") or 0) or not items:
            return out
        page += 1


# ── 동별(2026-12-06 사용자 '리치고 동·층 정보처럼'): 표제부 한 줄 = 건물 한 동. 공동주택 동만(상가·관리동 뺌) ──
# 필드 이름(dongNm·grndFlrCnt·ugrndFlrCnt·hhldCnt·heit·mainPurpsCdNm)은 건축HUB 표제부 명세 기준. 이 세션은 apis.data.go.kr 이
# 막혀 실제 응답으로는 러너 첫 실행에서 확인(못 읽은 칸은 None)

def dong_key(name: str | None) -> str:
    """'제101동'·'101동'·'101' → '101', '가동' → '가'. 국토부 실거래 aptDong('101'·'이')과 맞추는 열쇠."""
    s = (name or "").strip().replace(" ", "")
    if s.startswith("제") and len(s) > 1 and s[1].isdigit():
        s = s[1:]
    return s[:-1] if s.endswith("동") and len(s) > 1 else s


# 2026-12-06 첫 수집: '공동주택' 용도로 경비실·지하주차장·관리사무소 등 부속 건물도 들어옴(9,319개 중 2,814개) →
# 세대가 있거나, 동 이름이 번호·한 글자(가·A)이고 3층 이상인 것만
_FACILITY = re.compile(r"주차|경비|관리|상가|어린이|경로|도서|보육|커뮤니티|주민|복리|기계|전기|펌프|근린|부대|문주|정자|게이트|유치원|노인|공동시설|기전")
_DONG_OK = re.compile(r"^(\d{1,4}|[가-힣]|[A-Za-z])$")


def dong_rows(items: list[dict]) -> list[dict]:
    out: dict[str, dict] = {}
    for i in items:
        hh = int(_f(i.get("hhldCnt")))
        k = dong_key(i.get("dongNm"))
        if not k or _FACILITY.search(k) or "부속" in (i.get("mainAtchGbCdNm") or ""):
            continue
        if not (hh > 0 or (_DONG_OK.match(k) and _f(i.get("grndFlrCnt")) >= 3 and "공동주택" in (i.get("mainPurpsCdNm") or ""))):
            continue
        r = {"dong": k, "floors": int(_f(i.get("grndFlrCnt"))) or None, "ugrnd": int(_f(i.get("ugrndFlrCnt"))) or None,
             "hhld": hh or None, "height": _f(i.get("heit")) or None}
        if k not in out or (r["hhld"] or 0) > (out[k]["hhld"] or 0):   # 같은 동이 두 줄이면 세대 많은 쪽
            out[k] = r
    return sorted(out.values(), key=lambda r: (len(r["dong"]), r["dong"]))


def fetch_dongs(bjd_code: str, jibun: str, get=None, sleep=None) -> list[dict] | None:
    """대표 지번의 표제부 전부 → 동별 행(지번을 못 읽으면 None).
    2026-12-06 첫 수집: 503·빈 응답이 13% — 관심 단지(미사 큰 단지)가 두 번 다 실패 → 한 번에 받는 줄 수를 줄여 두 번 더(100 → 30 → 10)"""
    import time
    from collector.sources.molit import ApiError
    get, sleep = get or _get_json, sleep or time.sleep
    p = params(bjd_code, jibun)
    if p is None:
        return None
    for n in (100, 30, 10):
        try:
            items, page = [], 1
            while True:
                j = get(TITLE_URL, {**p, "numOfRows": n, "pageNo": page, "_type": "json"})
                got = _items(j)
                items += got
                if page * n >= int(j["response"]["body"].get("totalCount") or 0) or not got or page * n >= 500:
                    return dong_rows(items)
                page += 1
        except ApiError:
            if n == 10:
                raise
            sleep(3)
