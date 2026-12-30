"""새로 생기는 역 위치 교차검증용 자료 받기: 오픈스트리트맵(공사·계획 역과 선로, Overpass)과 위키데이터(역 좌표).

이 저장소 GitHub 자동 작업에서만 돈다(클라우드 세션에서는 두 주소가 막혀 있음). 한 번에 한 번씩만 부르고 403·429 면 멈춘다.
결과는 로그에 한 줄씩: OSM역 / OSM선 / WD
"""
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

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
W = """SELECT ?s ?ko ?c ?st ?open WHERE {
  SERVICE wikibase:box { ?s wdt:P625 ?c . bd:serviceParam wikibase:cornerSouthWest "Point(126.5 37.1)"^^geo:wktLiteral ; wikibase:cornerNorthEast "Point(127.35 37.95)"^^geo:wktLiteral . }
  ?s wdt:P31/wdt:P279* wd:Q719456 . ?s rdfs:label ?ko FILTER(LANG(?ko)="ko")
  OPTIONAL { ?s wdt:P5817 ?u . ?u rdfs:label ?st FILTER(LANG(?st)="en") } OPTIONAL { ?s wdt:P1619 ?open } }"""


def get(url, data=None, head=None):
    r = urllib.request.Request(url, data=data, headers={**UA, **(head or {})})
    try:
        with urllib.request.urlopen(r, timeout=150) as f:
            return json.load(f)
    except urllib.error.HTTPError as e:
        print("멈춤 HTTP", e.code, url.split("/")[2], file=sys.stderr)
    except OSError as e:
        print("멈춤", type(e).__name__, url.split("/")[2], file=sys.stderr)


o = get("https://overpass-api.de/api/interpreter", urllib.parse.urlencode({"data": Q}).encode())
for e in (o or {}).get("elements", []):
    t = e.get("tags", {})
    if e.get("geometry"):
        g = e["geometry"]
        print("OSM선\t" + json.dumps([t.get("name"), t.get("railway"), t.get("construction") or t.get("proposed"), [[round(p["lat"], 5), round(p["lon"], 5)] for p in g]], ensure_ascii=False))
    else:
        c = e.get("center") or e
        if c.get("lat"):
            print("OSM역\t" + json.dumps([round(c["lat"], 5), round(c["lon"], 5), {k: v for k, v in t.items() if not k.startswith(("name:", "source", "wiki", "addr")) or k in ("name:ko", "wikidata")}], ensure_ascii=False))
w = get("https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": W, "format": "json"}), head={"Accept": "application/sparql-results+json"})
for b in (w or {}).get("results", {}).get("bindings", []):
    print("WD\t" + json.dumps([b["ko"]["value"], b["c"]["value"], b.get("st", {}).get("value"), b.get("open", {}).get("value", "")[:10], b["s"]["value"].rsplit("/", 1)[1]], ensure_ascii=False))
