"""리치고(m.richgo.ai) 공식 MCP 서버에서 단지별 매물 수·최저·최고 호가 읽기 (2026-12-23 사용자 '사이트에 자동으로').

주소 https://m.richgo.ai/api/mcp (JSON-RPC, 키 없음·조회 전용, IP 당 10분 120회). 쓰는 도구 2개:
- search_apartments(query) → results[]: danji_id, name, address(도로명)
- get_apartment_overview(danji_id) → address{road, jibun}, pyeongs[]: private_area_m2 '59.59~59.96',
  sale_listings{count, asking_min_manwon, asking_max_manwon, as_of}
이용 조건(2026-12-23 확인, m.richgo.ai/developers/mcp.html): 전국 단지를 훑는 대량 수집 금지, 숫자를 옮길 때 출처·기준일·url.
★ 같은 문서가 "화면을 만들거나 대량으로 받아야 한다면 REST API 를, 에이전트에서 질문에 답하게 하려면 MCP 를 쓰세요"라고 안내한다
  → 개인 화면에 써도 되는지 리치고 허락을 받기 전에는 돌리지 않는다(richgo.yml 예약 꺼 둠).
→ 관심·대장 단지 몇십 곳만 주 2회, 5초 넘게 쉬며 한 번씩. 비밀 문구로 잠긴 user_state 에만 저장(공개 data.json·저장소·로그에 숫자 금지).
이름을 밝히는 User-Agent. 403·429·연결 끊김·모르는 응답이면 그 자리에서 멈춘다(우회 없음).
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

URL = "https://m.richgo.ai/api/mcp"
UA = "house-check/1.0 (personal use, low volume)"
PAUSE = 5.2   # 10분 120회 = 5초에 한 번보다 느리게


class Stop(RuntimeError):
    """막힘·끊김·모르는 응답 → 이번 실행은 여기서 끝."""


class Client:
    def __init__(self, opener=urllib.request.urlopen, sleep=time.sleep, pause: float = PAUSE):
        self.opener, self.sleep, self.pause, self.calls = opener, sleep, pause, 0

    def tool(self, name: str, args: dict) -> dict:
        if self.calls:
            self.sleep(self.pause)
        self.calls += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self.calls, "method": "tools/call", "params": {"name": name, "arguments": args}}).encode()
        req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": UA})
        try:
            with self.opener(req, timeout=30) as r:
                d = json.load(r)
        except urllib.error.HTTPError as e:
            raise Stop(f"HTTP {e.code}") from None
        except (OSError, ValueError) as e:
            raise Stop(type(e).__name__) from None
        res = d.get("result") if isinstance(d, dict) else None
        if not isinstance(res, dict) or res.get("isError") or not isinstance(res.get("structuredContent"), dict):
            raise Stop("응답 형식이 다름")
        return res["structuredContent"]

    def search(self, q: str) -> list[dict]:
        return self.tool("search_apartments", {"query": q[:40]}).get("results") or []

    def overview(self, danji_id: str) -> dict:
        return self.tool("get_apartment_overview", {"danji_id": danji_id})


BRAND = (("지에스", "GS"), ("에스케이", "SK"), ("엘지", "LG"))   # 리치고는 영문으로 적은 곳이 있음(2026-12-23)


def queries(c: dict) -> list[str]:
    """찾을 이름 후보(많아야 4개). c: apt_name, kapt_name, umd_name."""
    out = []
    for n in (c.get("apt_name"), c.get("kapt_name")):
        n = re.sub(r"\(.*?\)", "", n or "").strip()
        if n:
            out += [re.sub(r"\s+", "", n), re.sub(r"아파트$", "", re.sub(r"\s+", "", n))]
    for k, e in BRAND:
        out[:0] = [q.replace(k, e) for q in out if k in q and q.endswith(k)]
    out.append(f"{c.get('umd_name') or ''} {re.sub(r'아파트$', '', re.sub(r'[(].*?[)]', '', c.get('apt_name') or '').strip())}".strip())
    return [q for q in dict.fromkeys(out) if len(q) >= 2][:4]


def _tail(s: str | None, n: int = 2) -> str:
    """주소 끝 두 마디('고덕로 333', '망월동 1162'). 비교용."""
    w = re.sub(r"\(.*?\)", "", s or "").split()
    return " ".join(w[-n:]) if len(w) >= n else ""


def same_road(c: dict, addr: str | None) -> bool:
    a = _tail(c.get("road_addr"))
    return bool(a) and a == _tail(addr)


def same_place(c: dict, addr: dict) -> bool:
    """도로명 또는 '동 지번'이 같은 곳만. 이름만 비슷한 것은 연결하지 않는다."""
    j = f"{(c.get('umd_name') or '').split()[-1] if c.get('umd_name') else ''} {c.get('jibun') or ''}".strip()
    return same_road(c, addr.get("road")) or (" " in j and j == _tail(addr.get("jibun")))


def find(cl: Client, c: dict) -> tuple[str, dict] | None:
    """(danji_id, 개요). 주소가 맞는 단지를 못 찾으면 None."""
    seen = set()
    for q in queries(c):
        rs = cl.search(q)
        rs = sorted(rs, key=lambda r: not same_road(c, r.get("address")))[:2]   # 도로명이 같은 것 먼저, 개요는 후보 2개까지만
        for r in rs:
            i = r.get("danji_id")
            if not i or i in seen:
                continue
            seen.add(i)
            o = cl.overview(i)
            if same_place(c, o.get("address") or {}):
                return i, o
    return None


def rows(o: dict) -> dict[str, list[list]]:
    """{기준일: [[전용 하한, 상한, 매물 수, 최저, 최고], …]} — 전용 40㎡ 이상, 매물이 있는 면적만.
    0건은 넣지 않는다(면적 칸을 다르게 묶어 0 으로 보이는 단지가 있어 '없음'과 구분이 안 됨 → 화면은 직접 저장한 값을 그대로 씀).
    한 칸에 다른 면적이 섞이기도 한다('50.48~59.97') → 상한·하한을 그대로 두고 화면이 거른다."""
    out: dict[str, list[list]] = {}
    for p in o.get("pyeongs") or []:
        s, a = p.get("sale_listings") or {}, [float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(p.get("private_area_m2") or ""))]
        n, d, lo, hi = s.get("count"), s.get("as_of"), s.get("asking_min_manwon"), s.get("asking_max_manwon")
        if not a or not n or not re.fullmatch(r"\d{4}-\d\d-\d\d", str(d or "")) or min(a) < 40 or not (lo and hi and 1000 <= lo <= hi):
            continue
        out.setdefault(d, []).append([min(a), max(a), int(n), int(lo), int(hi)])
    return out
