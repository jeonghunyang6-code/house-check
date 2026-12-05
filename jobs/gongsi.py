"""공동주택 공시가격(호별) → 단지·면적군 중앙값 (complex_gongsi, 0091). 계획 탭 '해마다 내는 세금'(2026-12-04 사용자).

원자료: 공공데이터포털 파일데이터 3073746 '국토교통부_주택 공시가격 정보_YYYY0101'(1,585만 행 CSV, zip 약 155MB, 해마다 10월 등록).
키 없는 공개 파일이라 collector/datagokr_file 순서로 받는다(보안문자 나오면 멈춤). 원본은 data/raw 처럼 저장소에 두지 않는다.

    python -m jobs.gongsi --file 공시가격.zip [--db psql]

단지 연결: 공시가격 행의 (법정동코드, 본번, 부번) = complexes (bjd_code, jibun). 면적군 = floor(전용면적) — deals 와 같다.
특수지코드: 0 일반, 1 산(금호2 '산69-1' 등으로 확인), 2 가지번('가-238'), 6 블록(BL) — 2026-12-04 원자료 대조.
지번으로 못 찾은 단지는 (시군구, 도로명주소)로 한 번 더, 단 이름이 서로 들어 있을 때만(재건축 뒤 새 단지 가격이 옛 단지로 붙는 것 막기:
개포주공4단지 ↔ 개포자이프레지던스는 같은 도로명이지만 안 붙임).
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
import zipfile
from collections import defaultdict
from statistics import median

from collector.db import DbError, connect, lit, select

CAP = ("11", "41", "28")   # 서울·경기·인천


def jibun_key(bjd: str, bon: str, bu: str, special: str = "0") -> tuple[str, str]:
    b, s = int(bon or 0), int(bu or 0)
    return bjd, ("산" if special == "1" else "") + (f"{b}-{s}" if s else str(b))


def norm_jibun(j: str | None) -> str | None:
    """complexes.jibun '1162'·'693-1'·'0693-0001'·'산69-1' → '1162'·'693-1'·'산69-1'. 가지번·블록 등 문자 섞인 지번은 None."""
    if not j:
        return None
    j = j.strip()
    san = j.startswith("산")
    b, _, s = j[1:].strip().partition("-") if san else j.partition("-")
    if not b.isdigit() or (s and not s.isdigit()):
        return None
    return ("산" if san else "") + (f"{int(b)}-{int(s)}" if s and int(s) else str(int(b)))


def road_key(sgg: str, road: str | None) -> tuple[str, str] | None:
    """(시군구 5자리, 도로명주소 띄어쓰기 없앰). 공시 파일은 '서울특별시 강동구 고덕로 399' → 시·구 떼고 '고덕로399'."""
    return (sgg, re.sub(r"\s+", "", road)) if road else None


def name_key(n: str) -> str:
    """'삼각아파트C동' → '삼각', '북한산 두산위브(2차)' → '북한산두산위브'"""
    n = re.sub(r"\s|아파트|\(.*?\)", "", n or "")
    return re.sub(r"[A-Za-z0-9]+동$", "", n)


def same_name(a: str, b: str) -> bool:
    a, b = name_key(a), name_key(b)
    return len(a) >= 2 and len(b) >= 2 and (a in b or b in a)


def aggregate(rows, want: dict[tuple[str, str], list[str]],
              want_road: dict[tuple[str, str], list[tuple[str, str]]] | None = None) -> dict[tuple[str, int], list[int]]:
    """CSV 행(dict) → {(apt_seq, 면적군): [공시가격 원]}. want = {(법정동코드, 지번): [apt_seq…]},
    want_road = {(시군구, 도로명): [(apt_seq, 단지명)…]} — 지번으로 하나도 못 찾은 단지에만 쓴다."""
    out: dict[tuple[str, int], list[int]] = defaultdict(list)
    road: dict[tuple[str, int], list[int]] = defaultdict(list)
    for r in rows:
        bjd = r["법정동코드"]
        if not bjd.startswith(CAP):
            continue
        try:
            ag, won = int(float(r["전용면적"])), int(r["공시가격"])
        except ValueError:
            continue
        sp = r.get("특수지코드", "0") or "0"
        seqs = want.get(jibun_key(bjd, r["본번"], r["부번"], sp)) if sp in ("0", "1") else None
        for s in seqs or ():
            out[(s, ag)].append(won)
        if want_road and not seqs:
            parts = (r.get("도로명주소") or "").split(" ", 2)
            k = road_key(bjd[:5], parts[2]) if len(parts) == 3 else None
            for s, nm in want_road.get(k, ()):
                if same_name(nm, r.get("단지명", "")):
                    road[(s, ag)].append(won)
    got = {s for s, _ in out}
    for (s, ag), v in road.items():
        if s not in got:
            out[(s, ag)] = v
    return out


def summarize(agg: dict[tuple[str, int], list[int]], year: int) -> list[tuple]:
    """(apt_seq, area_group, year, n, 중앙값·최소·최대 만원)"""
    return [(s, ag, year, len(v), round(median(v) / 1e4), round(min(v) / 1e4), round(max(v) / 1e4)) for (s, ag), v in sorted(agg.items())]


def open_csv(path: str):
    if path.endswith(".zip"):
        z = zipfile.ZipFile(path)
        big = max(z.infolist(), key=lambda i: i.file_size)   # 본 자료(샘플·레이아웃 말고)
        return io.TextIOWrapper(z.open(big), encoding="utf-8-sig", newline="")
    return open(path, encoding="utf-8-sig", newline="")


def load(db, path: str) -> int:
    want: dict[tuple[str, str], list[str]] = defaultdict(list)
    want_road: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for c in select(db, "SELECT apt_seq, apt_name, bjd_code, region_code, jibun, road_addr FROM complexes WHERE bjd_code IS NOT NULL"):
        if not c["bjd_code"].startswith(CAP):
            continue
        j = norm_jibun(c["jibun"])
        if j:
            want[(c["bjd_code"], j)].append(c["apt_seq"])
        for sgg in {c["bjd_code"][:5], c["region_code"]}:   # 구 개편(인천 남구 → 미추홀구 등)으로 둘이 다를 때
            k = road_key(sgg, c["road_addr"])
            if k:
                want_road[k].append((c["apt_seq"], c["apt_name"]))
    f = open_csv(path)
    rd = csv.DictReader(f)
    first = next(rd)
    year = int(first["기준연도"])
    import itertools
    rows = summarize(aggregate(itertools.chain([first], rd), want, want_road), year)
    print(f"  공시가격 {year}: 단지·면적군 {len(rows):,}행, 단지 {len({r[0] for r in rows}):,}곳 (수도권 단지 지번 {len(want):,}개 중)")
    if not rows:
        return 1
    stmts = ["BEGIN;", f"DELETE FROM complex_gongsi WHERE year = {year};"]
    for i in range(0, len(rows), 2000):
        stmts.append("INSERT INTO complex_gongsi (apt_seq, area_group, year, n, med_10k, min_10k, max_10k) VALUES "
                     + ", ".join(f"({lit(r[0])}, {r[1]}, {r[2]}, {r[3]}, {r[4]}, {r[5]}, {r[6]})" for r in rows[i:i + 2000]) + ";")
    stmts.append("COMMIT;")
    db.query("\n".join(stmts))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--db", choices=["api", "psql"])
    a = ap.parse_args(argv)
    try:
        return load(connect(a.db), a.file)
    except DbError as e:
        print(f"[gongsi] 실패: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
