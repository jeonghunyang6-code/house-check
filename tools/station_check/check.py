"""새로 생기는 역 위치 교차검증: 사이트에 나온 좌표(data2.json v2_proj)와 projects.py 손좌표를 오픈스트리트맵(공사·계획 역과 선로, Overpass)과 맞댄다.

이 저장소 GitHub 자동 작업에서만 돈다(클라우드 세션에서는 주소가 막혀 있음). 한 번에 한 번씩만 부르고 403·429 면 멈춘다.
주소로만 넣은 역(geo_stations)은 사이트를 다시 만든 뒤의 좌표로 본다. 로그: 역마다 가장 가까운 공사 역과 선로까지의 거리, 150m 넘으면 앞에 ⚠.
오픈스트리트맵도 사람이 고치는 지도라, 어긋나면 기사·고시의 위치나 역 간격으로 한 번 더 본다. 자료 © OpenStreetMap contributors
"""
import json
import math
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, ".")
from collector.projects import PROJECTS  # noqa: E402

UA = {"User-Agent": "house-check station position check (personal, low volume)"}
BOX = "37.10,126.50,37.95,127.35"
Q = f"""[out:json][timeout:120][bbox:{BOX}];
(nwr["railway"~"^(construction|proposed|planned)$"]["name"][!"highway"];
 node["railway"~"^(construction|proposed|planned)$"];
 nwr["construction:railway"~"station|halt|tram_stop|stop"]; nwr["proposed:railway"~"station|halt|tram_stop|stop"]; nwr["planned:railway"~"station|halt|tram_stop|stop"];
 nwr["construction"~"^(station|halt|tram_stop)$"]; nwr["proposed"~"^(station|halt|tram_stop)$"];
 nwr["construction:public_transport"]; nwr["proposed:public_transport"];
 nwr["railway"~"^(station|halt|tram_stop)$"]["start_date"~"^202[6-9]"]; nwr["railway"="station"]["opening_date"];);
out tags center;
way["railway"~"^(construction|proposed)$"]; out tags geom;"""
def get(url, data=None, head=None):
    r = urllib.request.Request(url, data=data, headers={**UA, **(head or {})})
    try:
        with urllib.request.urlopen(r, timeout=150) as f:
            return json.load(f)
    except urllib.error.HTTPError as e:
        print("멈춤 HTTP", e.code, url.split("/")[2], file=sys.stderr)
    except OSError as e:
        print("멈춤", type(e).__name__, url.split("/")[2], file=sys.stderr)


def dist(a, b, c, d):
    return math.hypot((a - c) * 111000, (b - d) * 111000 * math.cos(math.radians(37.5)))


def seg(p, a, b):
    """점 p 에서 선분 a-b 까지(m)"""
    k = math.cos(math.radians(37.5)) * 111000
    (ax, ay), (bx, by) = [((q[1] - p[1]) * k, (q[0] - p[0]) * 111000) for q in (a, b)]
    dx, dy = bx - ax, by - ay
    n = dx * dx + dy * dy
    t = max(0, min(1, -(ax * dx + ay * dy) / n)) if n else 0
    return math.hypot(ax + t * dx, ay + t * dy)


def main():
    o = get("https://overpass-api.de/api/interpreter", urllib.parse.urlencode({"data": Q}).encode())
    site = get("https://house-check-brown.vercel.app/data2.json")
    if not o or not site:
        return 1
    stations, lines = [], []
    for e in o["elements"]:
        t = e.get("tags", {})
        if e.get("geometry"):
            lines.append((t.get("name") or "", [(g["lat"], g["lon"]) for g in e["geometry"]]))
        elif t.get("name") and not t["name"].endswith("선"):
            c = e.get("center") or e
            if c.get("lat"):
                stations.append((t["name"], c["lat"], c["lon"]))
    pos = {(p["name"], s[0]): (s[1], s[2]) for p in site["v2_proj"] for s in p.get("new_stations") or []}
    pos.update({(p.name, s[0]): (s[1], s[2]) for p in PROJECTS for s in p.new_stations})
    bad = 0
    for (proj, st), p in pos.items():
        near = min(((dist(*p, a, b), n) for n, a, b in stations), default=(1e9, ""))
        line = min(((min(seg(p, a, b) for a, b in zip(g, g[1:])), n) for n, g in lines if len(g) > 1), default=(1e9, ""))
        off = near[0] if near[0] < 900 else line[0]
        bad += off > 150
        print(f"{'⚠' if off > 150 else ' '} {proj[:16]} · {st}: 역 {near[1]} {near[0]:.0f}m · 선로 {line[1]} {line[0]:.0f}m")
    print(f"새 역 {len(pos)}곳 중 150m 넘게 어긋남 {bad}곳")
    return 0


if __name__ == "__main__":
    sys.exit(main())
