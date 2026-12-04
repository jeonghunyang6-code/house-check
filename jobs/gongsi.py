"""공동주택 공시가격(호별) → 단지·면적군 중앙값 (complex_gongsi, 0091). 계획 탭 '해마다 내는 세금'(2026-12-04 사용자).

원자료: 공공데이터포털 파일데이터 3073746 '국토교통부_주택 공시가격 정보_YYYY0101'(1,585만 행 CSV, zip 약 155MB, 해마다 10월 등록).
키 없는 공개 파일이라 collector/datagokr_file 순서로 받는다(보안문자 나오면 멈춤). 원본은 data/raw 처럼 저장소에 두지 않는다.

    python -m jobs.gongsi --file 공시가격.zip [--db psql]

단지 연결: 공시가격 행의 (법정동코드, 본번, 부번) = complexes (bjd_code, jibun). 일반 지번(특수지코드 0·1)만. 면적군 = floor(전용면적) — deals 와 같다.
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
import zipfile
from collections import defaultdict
from statistics import median

from collector.db import DbError, connect, lit, select

CAP = ("11", "41", "28")   # 서울·경기·인천


def jibun_key(bjd: str, bon: str, bu: str) -> tuple[str, str]:
    b, s = int(bon or 0), int(bu or 0)
    return bjd, f"{b}-{s}" if s else str(b)


def norm_jibun(j: str | None) -> str | None:
    """complexes.jibun '1162'·'693-1'·'0693-0001' → '1162'·'693-1'. 산·문자 섞인 지번은 None."""
    if not j:
        return None
    b, _, s = j.strip().partition("-")
    if not b.isdigit() or (s and not s.isdigit()):
        return None
    return f"{int(b)}-{int(s)}" if s and int(s) else str(int(b))


def aggregate(rows, want: dict[tuple[str, str], list[str]]) -> dict[tuple[str, int], list[int]]:
    """CSV 행(dict) → {(apt_seq, 면적군): [공시가격 원]}. want = {(법정동코드, 지번): [apt_seq…]}"""
    out: dict[tuple[str, int], list[int]] = defaultdict(list)
    for r in rows:
        bjd = r["법정동코드"]
        if not bjd.startswith(CAP) or r.get("특수지코드", "0") not in ("0", "1", ""):
            continue
        seqs = want.get(jibun_key(bjd, r["본번"], r["부번"]))
        if not seqs:
            continue
        try:
            ag, won = int(float(r["전용면적"])), int(r["공시가격"])
        except ValueError:
            continue
        for s in seqs:
            out[(s, ag)].append(won)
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
    for c in select(db, "SELECT apt_seq, bjd_code, jibun FROM complexes WHERE bjd_code IS NOT NULL AND jibun IS NOT NULL"):
        j = norm_jibun(c["jibun"])
        if j and c["bjd_code"].startswith(CAP):
            want[(c["bjd_code"], j)].append(c["apt_seq"])
    f = open_csv(path)
    rd = csv.DictReader(f)
    first = next(rd)
    year = int(first["기준연도"])
    import itertools
    rows = summarize(aggregate(itertools.chain([first], rd), want), year)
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
