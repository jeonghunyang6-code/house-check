"""자료 자동 점검의 판정(순수 함수). 읽기·보내기는 jobs/data_check.py (2026-12-26 사용자 '자동 점검 만들기').

왜: 12-05 생활권 번호를 다시 매긴 뒤 입주 예정 379건 중 229건이 다른 동네에 붙은 채 3주 동안 화면에 나왔다.
수집은 '성공'으로 끝나 실패 알림(collector/ops.py)에는 안 걸린다 → 배포 전에 자료 자체를 본다.

① 위치   엉뚱한 시군구·동네에 붙은 줄이 있는가 (한 줄이라도 알림)
② 급변   지난번 점검 때보다 줄 수·화면 자료가 크게 줄었는가, 지수·지역 시세가 하루 만에 튀었는가
③ 오래됨 자료마다 들어와야 할 때가 지났는가

막음(block) = 화면이 크게 틀릴 것: 위치 BLOCK_SHARE 이상, 줄 수·화면 자료 반 토막, 화면이 쓰는 자료가 통째로 사라짐, 여러 지역 시세가 한꺼번에 튐.
나머지는 알리기만 하고 배포한다. 숫자 기준은 모두 🔧(2026-12-26 실제 자료의 최댓값보다 조금 넉넉하게).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

BLOCK_SHARE, BLOCK_ROWS = 0.05, 20     # 🔧 틀린 줄이 5% 이상이면서 20줄 이상
DROP, HALF = 0.20, 0.50                # 🔧 줄 수가 하루에 20% 줄면 알림, 반 토막이면 막음
KEY_MIN, KEY_DROP = 50, 0.30           # 🔧 화면 자료는 50개 넘는 것만 비교(3건짜리 청약 일정 등은 0이 될 수 있음)
PRICE_JUMP, PRICE_MANY = 0.10, 10      # 🔧 시군구 ㎡당 시세(180일 중앙값). 실제 최근 120일은 열흘에 최대 9.6%
ZONE_RENAMED = 0.30                    # 🔧 같은 번호의 동네 이름이 30% 넘게 바뀜 = 번호를 새로 매김
REPEAT_DAYS = 7                        # 안 풀린 문제는 이만큼 지나야 다시 알림

LABEL = {"complexes": "아파트 단지", "ref": "단지 기준 시세", "geo": "단지 좌표", "zoned": "생활권 붙은 단지", "lifezone": "생활권", "deals": "최근 90일 실거래",
         "rents": "최근 60일 전월세", "presale": "분양 공고", "ipju": "입주 예정", "redev": "재건축·재개발 구역", "kapt": "단지 기본정보", "rone": "부동산원 지수",
         "kb": "KB 매수심리", "region_monthly": "지역 월별 자료", "macro": "금리·통화량", "right": "분양권·입주권", "drive": "출퇴근 시간", "gongsi": "공시가격"}


@dataclass(frozen=True)
class Problem:
    key: str              # 같은 문제인지 보는 이름(로그에 찍힘 → 관심 단지·지역 이름을 넣지 않는다)
    text: str             # 텔레그램 한 줄(쉬운 말)
    block: bool = False
    event: bool = False   # 지난번과 비교한 것: 한 번 알리면 끝(기준이 새 값으로 바뀜). 아니면 풀릴 때까지 남는 문제


def _d(v) -> date | None:
    return date.fromisoformat(str(v)[:10]) if v else None


def places(rows: list[dict]) -> list[Problem]:
    """rows = [{k, name, bad, total, ex}] — ex 는 보기 단지 이름(공개 자료에서만)."""
    out = []
    for r in rows:
        bad, total = int(r["bad"] or 0), int(r["total"] or 0)
        if bad:
            ex = f" (예: {r['ex']})" if r.get("ex") else ""
            out.append(Problem("place:" + r["k"], f"{r['name']} {total:,}곳 중 {bad:,}곳이 다른 동네에 붙어 있어요{ex}",
                               block=bad >= BLOCK_ROWS and bad / max(total, 1) >= BLOCK_SHARE))
    return out


def counts(old: dict[str, int], new: dict[str, int]) -> list[Problem]:
    out = []
    for k, was in old.items():
        now = new.get(k, 0)
        if was and now < was * (1 - DROP):
            out.append(Problem("rows:" + k, f"{LABEL.get(k, k)} 자료가 {was:,}개에서 {now:,}개로 줄었어요", block=now <= was * HALF, event=True))
    return out


def screen(old: dict[str, int], new: dict[str, int], template: str) -> list[Problem]:
    """화면 자료(data.json) 칸마다 개수. 화면 코드가 더는 안 쓰는 칸은 일부러 뺀 것이라 보지 않는다."""
    out = []
    for k, was in old.items():
        if not re.search(r"\b" + re.escape(k) + r"\b", template):
            continue
        if k not in new:
            out.append(Problem("key:" + k, f"화면에 쓰는 자료 '{k}'가 통째로 빠졌어요", block=True, event=True))
        elif was >= KEY_MIN and new[k] < was * (1 - KEY_DROP):
            out.append(Problem("key:" + k, f"화면에 쓰는 자료 '{k}'가 {was:,}개에서 {new[k]:,}개로 줄었어요", block=new[k] <= was * HALF, event=True))
    return out


def prices(old: dict[str, float], new: dict[str, float], names: dict[str, str]) -> list[Problem]:
    hit = [(k, new[k] / v - 1) for k, v in old.items() if v and new.get(k) and abs(new[k] / v - 1) > PRICE_JUMP]
    if not hit:
        return []
    hit.sort(key=lambda x: -abs(x[1]))
    ex = ", ".join(f"{names.get(k, k)} {c:+.0%}" for k, c in hit[:3])
    return [Problem("price", f"시·구 시세가 지난번보다 크게 튀었어요: {ex}" + (f" 외 {len(hit) - 3}곳" if len(hit) > 3 else ""), block=len(hit) >= PRICE_MANY, event=True)]


def index_jumps(rows: list[dict]) -> list[Problem]:
    """rows = [{name, n, mx}] — 가장 최근 주에 한도보다 크게 움직인 지역 수. 다음 주 자료가 오면 풀린다."""
    return [Problem("index:" + r["k"], f"{r['name']}가 한 주 만에 최대 {float(r['mx']):.1f}{r['unit']} 움직였어요({int(r['n'])}개 지역). 자료가 잘못 들어왔을 수 있어요")
            for r in rows if int(r["n"] or 0)]


def fresh(rows: list[dict], today: date) -> list[Problem]:
    """rows = [{k, name, last, days}] — last 뒤로 days 일이 지나면 오래됨. last 가 없으면 자료 없음."""
    out = []
    for r in rows:
        last = _d(r["last"])
        if last is None:
            out.append(Problem("old:" + r["k"], f"{r['name']} 자료가 비어 있어요"))
        elif (today - last).days > int(r["days"]):
            out.append(Problem("old:" + r["k"], f"{r['name']} 자료가 {last.month}월 {last.day}일 것에서 멈춰 있어요({(today - last).days}일째)"))
    return out


def zones(old: dict[str, str], new: dict[str, str], picked: list[str], picked_old: dict[str, str]) -> list[Problem]:
    """생활권 번호. picked = 사용자가 고른 지역 중 생활권(비공개) → key 에는 번호를 넣지 않는다."""
    out = []
    for z in picked:
        was = picked_old.get(z)
        if z not in new:
            out.append(Problem("picked:gone", f"시장 탭에서 고르신 지역{f' ({was})' if was else ''}을 찾을 수 없어요. 동네 번호가 바뀐 것 같아요", block=True))
        elif was and new[z].split("·")[0] != was.split("·")[0]:
            out.append(Problem("picked:moved", f"시장 탭에서 고르신 지역이 '{was}'에서 '{new[z]}'로 바뀌었어요", block=True))
    both = [z for z in old if z in new]
    ch = sum(1 for z in both if old[z] != new[z][:6])
    if both and ch / len(both) > ZONE_RENAMED:
        out.append(Problem("zones", f"생활권 {len(both)}곳 중 {ch}곳의 번호가 다른 동네를 가리켜요. 동네 번호를 새로 매긴 것 같아요", block=True, event=True))
    return out


def plan(found: list[Problem], opened: dict[str, dict], today: date) -> tuple[list[Problem], list[str], dict[str, dict]]:
    """(이번에 알릴 것, 풀린 것의 글, 새로 저장할 열린 문제). opened = {key: {since, sent, text}}."""
    tell, keep = [], {}
    for p in found:
        was = None if p.event else opened.get(p.key)
        if was and not p.block and (today - _d(was["sent"])).days < REPEAT_DAYS:
            keep[p.key] = {**was, "text": p.text}
            continue
        tell.append(p)
        if not p.event:
            keep[p.key] = {"since": was["since"] if was else today.isoformat(), "sent": today.isoformat(), "text": p.text}
    return tell, [v["text"] for k, v in opened.items() if k not in keep], keep
