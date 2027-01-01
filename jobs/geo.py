"""단지 좌표 (collector/sgis.py, 0022). SGIS 는 이 클라우드 세션에서 막혀 있어 Actions(geo.yml)에서 돈다.

    python -m jobs.geo geocode --limit 5000   # 좌표 없는 단지 (최근 거래가 있는 단지 먼저)
    python -m jobs.geo stations               # 역이 빈 단지만 가장 가까운 역·업무지구 시간 연결(geocode 끝에도 저절로)
    python -m jobs.geo boundary               # 수도권 행정동 경계 → adm_dong·adm_adjacent (0023), 원본은 HC_ARCHIVE 에
    python -m jobs.geo lifezone               # 서울 지역생활권(OA-15527) ↔ 행정동 → seoul_lifezone (0024). pyproj·pyshp·shapely 필요

주소 후보(지번 → 도로명 → K-apt 도로명)를 차례로 넣고, 돌아온 법정동이 우리 단지의 법정동과 맞을 때만 쓴다.
다 실패하면 geo_method = 'none' 으로 표시하고 다시 부르지 않는다(--retry-none 으로 다시).
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import gzip
import json
import os

from collector.access import WALK_MAX_M, door_min
from collector.adjacency import adjacency, area_centroid, side_of
from collector.archive import open_store
from collector.db import Db, DbError, connect, lit, select
from collector.infra import dist_m, nearest
from collector.regions import REGIONS
from collector.sgis import Sgis, SgisError, SgisUnreachable, accept, address_candidates, moved_to, probe
from collector.sources.molit import mark_seen

KST = ZoneInfo("Asia/Seoul")
FAIL_STREAK = 20


OUTAGE_PAUSES = (60, 300)   # 2026-12-30: SGIS 가 몇 분씩 끊겼다 되기를 반복(02:51 실패 → 02:53 정상, UTC) → 쉬고 같은 주소를 다시. 그래도 안 되면 멈춘다


def run_geocode(db: Db, sg: Sgis, limit: int, retry_none: bool, today) -> int:
    cond = "c.geo_at IS NULL" + (" OR c.geo_method = 'none'" if retry_none else "")
    todo = select(db, f"""SELECT c.apt_seq, c.region_code, c.umd_name, c.jibun, c.road_addr, c.bjd_code, k.road_addr AS kapt_road
        FROM complexes c LEFT JOIN kapt_complexes k ON k.kapt_code = c.kapt_code
        WHERE ({cond})
        ORDER BY EXISTS (SELECT 1 FROM deals d WHERE d.apt_seq = c.apt_seq) DESC, c.region_code, c.apt_seq LIMIT {int(limit)}""")
    batch: list[str] = []
    ok = miss = err = streak = 0
    by: dict[str, int] = {}

    def flush():
        if batch:
            db.query("BEGIN;\n" + "\n".join(batch) + "\nCOMMIT;")
            batch.clear()

    pauses = list(OUTAGE_PAUSES)

    def geocode(addr):
        while True:
            try:
                return sg.geocode(addr)
            except SgisUnreachable:
                if not pauses:
                    raise
                flush()
                wait = pauses.pop(0)
                print(f"  SGIS 접속 불가 → {wait}초 쉬고 다시", file=sys.stderr, flush=True)
                time.sleep(wait)

    shown = 0
    for c in todo:
        hit, method, seen = None, "none", []
        try:
            rn = REGIONS.get(c["region_code"], "")
            for m, addr in address_candidates(rn, c["umd_name"], c["jibun"], c["road_addr"], c["kapt_road"]):
                h = geocode(addr)
                seen.append((addr, h))
                if accept(h, c["bjd_code"], c["umd_name"], rn):
                    hit, method = h, m
                    break
            if not hit and shown < 5:   # 못 찾은 이유를 볼 수 있게 처음 5곳만 SGIS 답을 남긴다(2026-10-27 화성 읍면)
                shown += 1
                print(f"  못 찾음 {c['apt_seq']} 우리 동 '{c['umd_name']}' 법정동 {c['bjd_code']}: "
                      + " | ".join(f"{a_} → {({k: h_.get(k) for k in ('leg_cd', 'leg_nm', 'sgg_nm')} if h_ else None)}" for a_, h_ in seen))
        except SgisUnreachable as e:   # 재시도 4번 끝에도 접속 못 함(약 3분) → 다음 단지도 같으니 멈추고 다음 날 다시(12-22·12-29 는 약 1시간씩 기다림)
            flush()
            print(f"  SGIS 접속 불가로 중단: {e} (좌표 {ok}개 받음, 나머지는 다음 실행에)", file=sys.stderr)
            new = moved_to()
            if new:
                print(f"::error::SGIS 서버 주소가 {new} 로 바뀐 듯 → collector/sgis.py BASE 를 확인하고 고칠 것", flush=True)
            else:   # 주소가 바뀐 것이면 다시 받아도 같으니 고쳐야 한다. 그냥 응답이 없는 것만 1시간 뒤 다시
                mark_seen("SGIS")
            return 2
        except SgisError as e:
            err += 1
            streak += 1
            print(f"  {c['apt_seq']}: 실패 {e}", file=sys.stderr)
            if streak >= FAIL_STREAK:
                flush()
                print(f"  실패가 {streak}번 연달아 이어져 중단 (좌표 {ok}개 받음)", file=sys.stderr)
                return 2
            continue
        streak = 0
        if hit:
            ok += 1
            by[method] = by.get(method, 0) + 1
            batch.append(f"UPDATE complexes SET lat = {lit(float(hit['y']))}, lng = {lit(float(hit['x']))}, adm_cd = {lit(hit.get('adm_cd'))}, "
                         f"adm_nm = {lit(hit.get('adm_nm'))}, geo_method = {lit(method)}, geo_at = {lit(today)} WHERE apt_seq = {lit(c['apt_seq'])};")
        else:
            miss += 1
            batch.append(f"UPDATE complexes SET geo_method = 'none', geo_at = {lit(today)} WHERE apt_seq = {lit(c['apt_seq'])};")
        if len(batch) >= 200:
            flush()
            print(f"  진행 {ok + miss}/{len(todo)}: 좌표 {ok} {by}, 못 찾음 {miss}, 실패 {err}")
    flush()
    left = select(db, "SELECT count(*) AS n FROM complexes WHERE geo_at IS NULL")[0]["n"]
    print(f"  좌표 {ok}개 {by}, 못 찾음 {miss}, 실패 {err}, 남은 단지 {left}개")
    return 1 if err else 0


def link_stations(db: Db) -> int:
    """좌표는 있는데 역이 빈 단지 → station 표에서 가장 가까운 역(직선, 약 5km 안). 이미 있는 값은 건드리지 않는다.
    전체 다시 연결은 jobs/infra.py stations(역 파일이 필요해 가끔 수동) → 그 뒤에 생긴 단지가 비어 있었다(2026-12-27)."""
    st = [{"name": s["name"], "lines": s["lines"], "lat": float(s["lat"]), "lng": float(s["lng"])}
          for s in select(db, "SELECT name, lines, lat, lng FROM station WHERE lat IS NOT NULL")]
    todo = select(db, "SELECT apt_seq, lat, lng FROM complexes WHERE lat IS NOT NULL AND station_name IS NULL")
    vals, near = [], 0
    for c in todo:
        s, d = nearest(float(c["lat"]), float(c["lng"]), st)
        if s:
            near += d <= 700
            vals.append(f"({lit(c['apt_seq'])}, {lit(s['name'])}, {lit(s['lines'])}, {d})")
    for i in range(0, len(vals), 1000):
        db.query("UPDATE complexes AS c SET station_name = v.n, station_lines = v.l, station_m = v.d "
                 f"FROM (VALUES {', '.join(vals[i:i + 1000])}) AS v(s, n, l, d) WHERE c.apt_seq = v.s AND c.station_name IS NULL;")
    print(f"  역이 빈 단지 {len(todo)}개 중 {len(vals)}개 연결(700m 안 {near}개), 나머지는 5km 안에 역 없음")
    return len(vals)


def link_access(db: Db) -> int:
    """역은 있는데 업무지구 시간이 빈 단지 → station_access(역별 시간)로 채운다. 역별 시간 다시 계산은 jobs/infra.py access(수동)."""
    acc: dict[str, list[dict]] = {}
    for a in select(db, "SELECT name, lat, lng, cbd_min, cbd_tr, ybd_min, ybd_tr, gbd_min, gbd_tr FROM station_access"):
        acc.setdefault(a["name"], []).append(a)
    todo = select(db, "SELECT apt_seq, lat, lng, station_name, station_m FROM complexes WHERE lat IS NOT NULL AND station_name IS NOT NULL "
                      f"AND station_m <= {WALK_MAX_M} AND h2_cbd_min IS NULL AND h2_ybd_min IS NULL AND h2_gbd_min IS NULL")
    vals = []
    for c in todo:
        same = acc.get(c["station_name"])
        if not same:
            continue
        a = min(same, key=lambda s: dist_m(float(c["lat"]), float(c["lng"]), float(s["lat"]), float(s["lng"])))   # 같은 이름 역(양평)은 가까운 쪽
        cell = [x for k in ("cbd", "ybd", "gbd") for x in ((door_min(c["station_m"], a[k + "_min"]), a[k + "_tr"]) if a[k + "_min"] is not None else (None, None))]
        vals.append(f"({lit(c['apt_seq'])}, {', '.join('NULL' if x is None else str(int(x)) for x in cell)})")
    for i in range(0, len(vals), 1000):
        db.query("UPDATE complexes AS c SET h2_cbd_min = v.a::int, h2_cbd_tr = v.b::smallint, h2_ybd_min = v.c::int, h2_ybd_tr = v.d::smallint, "
                 "h2_gbd_min = v.e::int, h2_gbd_tr = v.f::smallint "
                 f"FROM (VALUES {', '.join(vals[i:i + 1000])}) AS v(s, a, b, c, d, e, f) WHERE c.apt_seq = v.s AND c.h2_gbd_min IS NULL;")
    print(f"  업무지구 시간이 빈 단지 {len(todo)}개 중 {len(vals)}개 채움")
    return len(vals)


SIDO = {"11": "서울", "23": "인천", "31": "경기"}   # SGIS 시도 코드
YEARS = ("2025", "2024", "2023")


def run_boundary(db: Db, sg: Sgis, archive: str | None) -> int:
    sggs = [r["cd"] for sd in SIDO for r in sg.stage(sd)]
    year = next((y for y in YEARS if sg.hadm_boundary(sggs[0], y)), None)
    if not year:
        print("  경계 연도를 찾지 못함", file=sys.stderr)
        return 1
    feats = []
    for cd in sggs:
        fs = sg.hadm_boundary(cd, year)
        for f in fs:
            p = f.get("properties") or {}
            feats.append({"adm_cd": str(p.get("adm_cd")), "adm_nm": p.get("adm_nm") or "", "geometry": f.get("geometry") or {}})
        print(f"  {cd}: 행정동 {len(fs)}개", flush=True)
    adj = adjacency(feats)
    rows = []
    for f in feats:
        a, cx, cy = area_centroid(f["geometry"])
        rows.append("(" + ", ".join(lit(v) for v in (f["adm_cd"], f["adm_nm"], year, round(a / 1e6, 4), round(cx, 1), round(cy, 1),
                                                      side_of(f["adm_nm"]))) + ")")
    stmts = ["BEGIN;", "DELETE FROM adm_adjacent;", "DELETE FROM adm_dong;"]
    for i in range(0, len(rows), 500):
        stmts.append("INSERT INTO adm_dong (adm_cd, adm_nm, year, area_km2, cx, cy, han_side) VALUES " + ", ".join(rows[i:i + 500]) + ";")
    for i in range(0, len(adj), 1000):
        stmts.append("INSERT INTO adm_adjacent (a, b, shared, cross_river) VALUES "
                     + ", ".join(f"({lit(a)}, {lit(b)}, {n}, {lit(r)})" for a, b, n, r in adj[i:i + 1000]) + ";")
    stmts.append("COMMIT;")
    db.query("\n".join(stmts))
    if archive:
        fc = {"type": "FeatureCollection", "crs": "EPSG:5179", "year": year,
              "features": [{"type": "Feature", "properties": {"adm_cd": f["adm_cd"], "adm_nm": f["adm_nm"]}, "geometry": f["geometry"]}
                           for f in feats]}
        open_store(archive).put(f"hadm_{year}.geojson.gz", gzip.compress(json.dumps(fc, ensure_ascii=False).encode()))
    river = sum(1 for *_, r in adj if r)
    print(f"  {year}년 경계: 행정동 {len(feats)}개, 인접 {len(adj)}쌍 (한강 건너 {river}쌍)")
    return 0


LIFEZONE_PAGE = "https://data.seoul.go.kr/dataList/OA-15527/S/1/datasetView.do"
LIFEZONE_FILE = "https://datafile.seoul.go.kr/bigfile/iot/inf/nio_download.do?&useCache=false"
LIFEZONE_CRS = ("EPSG:5186", "EPSG:5181", "EPSG:5174", "EPSG:2097", "EPSG:5179")   # 파일에 .prj 가 없어 맞는 것을 고른다


def run_lifezone(db: Db) -> int:
    """서울 열린데이터광장 생활권경계 shp(공개 파일 1개)를 받아 행정동 중심이 어느 지역생활권에 드는지 잇는다."""
    import io
    import re
    import urllib.parse
    import urllib.request
    import zipfile

    import shapefile                       # pyshp
    from pyproj import Transformer
    from shapely.geometry import Point, shape

    ua = {"User-Agent": "house-check (personal research)"}
    page = urllib.request.urlopen(urllib.request.Request(LIFEZONE_PAGE, headers=ua), timeout=60).read().decode("utf-8", "replace")
    seq = re.search(r"downloadFile\('(\d+)'\)", page).group(1)
    body = urllib.parse.urlencode({"infId": "OA-15527", "infSeq": seq, "seq": seq}).encode()
    data = urllib.request.urlopen(urllib.request.Request(LIFEZONE_FILE, data=body, headers=ua), timeout=120).read()
    z = zipfile.ZipFile(io.BytesIO(data))
    base = next(n[:-4] for n in z.namelist() if n.lower().endswith(".shp"))
    sf = shapefile.Reader(shp=io.BytesIO(z.read(base + ".shp")), dbf=io.BytesIO(z.read(base + ".dbf")),
                          shx=io.BytesIO(z.read(base + ".shx")), encoding="cp949")
    zones = []
    for sr in sf.shapeRecords():
        label = sr.record["LABEL"]                     # '지역생활권(강남구_대치도곡)', '권역생활권(동남권)'
        m = re.match(r"(지역|권역)생활권\((.+)\)", label or "")
        if m:
            zones.append((m.group(1), m.group(2), shape(sr.shape.__geo_interface__)))
    dongs = select(db, "SELECT adm_cd, cx, cy FROM adm_dong WHERE adm_cd LIKE '11%'")
    best = None
    for crs in LIFEZONE_CRS:                           # 서울 행정동 중심이 가장 많이 생활권 안에 드는 좌표계
        tf = Transformer.from_crs("EPSG:5179", crs, always_xy=True)
        pts = {d["adm_cd"]: Point(*tf.transform(d["cx"], d["cy"])) for d in dongs}
        hit = sum(1 for p in pts.values() if any(k == "지역" and g.contains(p) for k, _, g in zones))
        if not best or hit > best[1]:
            best = (crs, hit, pts)
    crs, hit, pts = best
    rows = []
    for cd, p in pts.items():
        local = next((n for k, n, g in zones if k == "지역" and g.contains(p)), None)
        area = next((n for k, n, g in zones if k == "권역" and g.contains(p)), None)
        if local:
            rows.append(f"({lit(cd)}, {lit(local)}, {lit(area)}, 'centroid')")
    db.query("BEGIN;\nDELETE FROM seoul_lifezone;\n" + (("INSERT INTO seoul_lifezone (adm_cd, local_zone, area_zone, method) VALUES "
                                                          + ", ".join(rows) + ";\n") if rows else "") + "COMMIT;")
    n_local = len({n for k, n, _ in zones if k == "지역"})
    print(f"  생활권 파일 좌표계 {crs}: 지역생활권 {n_local}개, 서울 행정동 {len(dongs)}개 중 {len(rows)}개 연결 (못 넣은 동 {len(dongs) - len(rows)})")
    return 0 if rows else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["geocode", "stations", "boundary", "lifezone", "check"])
    ap.add_argument("--archive", default=os.environ.get("HC_ARCHIVE"), help="boundary: 경계 원본을 둘 곳 (gh | dir:경로)")
    ap.add_argument("--limit", type=int, default=5000)
    ap.add_argument("--retry-none", action="store_true")
    ap.add_argument("--db", choices=["api", "psql"])
    a = ap.parse_args(argv)
    t0 = time.monotonic()
    if a.mode == "check":   # 접속만 확인(DB·키 안 씀). 새 주소·옛 주소·공공데이터포털(견줄 곳)을 20초 간격으로 세 번
        for i in range(3):
            for h in ("sgisapi.mods.go.kr", "sgisapi.kostat.go.kr", "apis.data.go.kr"):
                print(f"  {i + 1}회 {h}: {probe(h, 12)}", flush=True)
            time.sleep(20 if i < 2 else 0)
        return 0
    try:
        if a.mode == "boundary":
            rc = run_boundary(connect(a.db), Sgis(), a.archive)
        elif a.mode == "lifezone":
            rc = run_lifezone(connect(a.db))
        elif a.mode == "stations":
            db = connect(a.db)
            link_stations(db)
            link_access(db)
            rc = 0
        else:
            db = connect(a.db)
            rc = run_geocode(db, Sgis(), a.limit, a.retry_none, datetime.now(KST).date())
            link_stations(db)
            link_access(db)
    except (DbError, SgisError) as e:
        print(f"[geo] 실패: {e}", file=sys.stderr)
        rc = 1
    print(f"[geo] {a.mode} done in {time.monotonic() - t0:.0f}s rc={rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
