"""아파트위키 문서 연결 표 만들기 (apt_wiki, 0092). 매달 1회(.github/workflows/aptwiki.yml).

    python -m jobs.aptwiki [--db psql] [--dry]

1. 사이트맵(sitemap-core.xml) → 지역 페이지 목록(/region/<시도>/<시군구>)
2. 지역 페이지마다(1초 간격) JSON-LD 의 위키 문서 이름 → 우리 시군구 코드(collector/regions.py)에 붙임
   '경기/수원시'처럼 구 위 시 페이지는 그 시의 모든 구에 붙인다
3. 시군구마다 complexes 이름과 맞춤(collector/aptwiki.match) → apt_wiki 를 통째로 바꿈
403·429 가 나오면 바로 멈추고 표를 그대로 둔다(CLAUDE.md 접근 제한 우회 금지). 지역 페이지 20% 넘게 실패해도 안 바꾼다.
"""

from __future__ import annotations

import argparse
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

from collector import aptwiki as w
from collector.db import DbError, connect, lit, select
from collector.regions import REGIONS

UA = {"User-Agent": "house-check (personal research)"}
GAP_S = 1.0


class Blocked(Exception):
    pass


def get(url: str, opener=urllib.request.urlopen) -> str:
    try:
        with opener(urllib.request.Request(url, headers=UA), timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise Blocked(f"HTTP {e.code} {url}") from e
        raise


def codes_for(path: str) -> list[str]:
    """'/region/경기/수원시 장안구'(인코딩) → ['41111'], '/region/경기/수원시' → 수원시 구 전부, 모르면 []."""
    _, _, sido, name = urllib.parse.unquote(path).split("/", 3)
    full = f"{sido} {name}"
    return [c for c, n in REGIONS.items() if n == full] or [c for c, n in REGIONS.items() if n.startswith(full + " ")]


def build(db, fetch=get, sleep=time.sleep) -> tuple[list[tuple[str, str, str]], dict]:
    paths = w.region_paths(fetch(w.BASE + "/sitemap-core.xml"))
    titles: dict[str, set[str]] = defaultdict(set)
    stat = Counter(pages=len(paths))
    for p in paths:
        codes = codes_for(p)
        if not codes:
            stat["no_code"] += 1
            continue
        sleep(GAP_S)
        try:
            t = w.region_titles(fetch(w.BASE + p))
        except Blocked:
            raise
        except Exception as e:   # 한 페이지 실패는 건너뜀(아래 20% 기준)
            stat["fail"] += 1
            print(f"  실패 {urllib.parse.unquote(p)}: {e}", file=sys.stderr)
            continue
        for c in codes:
            titles[c].update(t)
    if stat["fail"] > 0.2 * max(1, len(paths) - stat["no_code"]):
        raise RuntimeError(f"지역 페이지 실패 {stat['fail']}곳 — 표를 바꾸지 않음")
    rows: list[tuple[str, str, str]] = []
    codes = sorted(titles)
    ours: dict[str, list[dict]] = defaultdict(list)
    for r in select(db, "SELECT apt_seq, apt_name, region_code, umd_name FROM complexes WHERE region_code IN ("
                    + ", ".join(lit(c) for c in codes) + ")") if codes else []:
        ours[r["region_code"]].append(r)
    for c in codes:
        for seq, (title, how) in w.match(ours[c], sorted(titles[c])).items():
            rows.append((seq, title, how))
            stat[how] += 1
    stat["titles"] = len(set().union(*titles.values())) if titles else 0
    return rows, dict(stat)


def save(db, rows: list[tuple[str, str, str]]) -> None:
    stmts = ["BEGIN;", "DELETE FROM apt_wiki;"]
    for i in range(0, len(rows), 2000):
        stmts.append("INSERT INTO apt_wiki (apt_seq, title, how) VALUES "
                     + ", ".join(f"({lit(s)}, {lit(t)}, {lit(h)})" for s, t, h in rows[i:i + 2000]) + ";")
    stmts.append("COMMIT;")
    db.query("\n".join(stmts))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", choices=["api", "psql"])
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    try:
        db = connect(a.db)
        rows, stat = build(db)
        print(f"[aptwiki] 지역 {stat.get('pages')}·실패 {stat.get('fail', 0)}·코드 없음 {stat.get('no_code', 0)}, 위키 문서 {stat.get('titles')}, "
              f"연결 {len(rows):,} (같음 {stat.get('same', 0)}·순서 {stat.get('order', 0)}·동 {stat.get('umd', 0)}·포함 {stat.get('contain', 0)})")
        if not rows:
            return 1
        if not a.dry:
            save(db, rows)
        return 0
    except Blocked as e:
        print(f"[aptwiki] 막힘 → 멈춤, 표 그대로: {e}", file=sys.stderr)
        return 1
    except (DbError, RuntimeError, urllib.error.URLError) as e:
        print(f"[aptwiki] 실패: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
