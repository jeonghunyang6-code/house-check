"""R9 인지도(검색량) 수집 (collector/searchtrend.py → complex_search, 0057). NAVER API HUB 검색어 트렌드, 한 번에 limit 개 요청까지.
대상: 🔧 300세대 이상이고 최근 1년 거래가 있는 단지, 큰 단지부터. 이번 달에 받은 단지는 건너뛴다.

    python -m jobs.searchtrend --limit 900
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

from collector.db import Db, DbError, connect, lit, select
from collector.searchtrend import PER_CALL, body, call, index, keywords
from collector.sources.molit import ApiError, QuotaExceeded

KST = ZoneInfo("Asia/Seoul")
MONTHS = 12
MIN_HH = 300


def window(today: date) -> tuple[str, str]:
    """지난달까지 MONTHS 개월 (YYYY-MM-01 ~ 지난달 말일)."""
    y, m = today.year, today.month - 1
    if m == 0:
        y, m = y - 1, 12
    end = date(y + (m == 12), m % 12 + 1, 1).toordinal() - 1
    sy, sm = y, m - MONTHS + 1
    while sm < 1:
        sy, sm = sy - 1, sm + 12
    return f"{sy}-{sm:02d}-01", date.fromordinal(end).isoformat()


def run(db: Db, limit: int, today: date, call=call, retry_zero: bool = False, minutes: float = 0, clock=time.monotonic) -> int:
    cx = select(db, f"""SELECT c.apt_seq, c.apt_name, c.umd_name, k.kapt_name FROM complexes c JOIN kapt_complexes k ON k.kapt_code = c.kapt_code
WHERE k.households >= {MIN_HH}
  AND c.apt_seq IN (SELECT DISTINCT apt_seq FROM deals WHERE contract_month >= to_char({lit(today)}::date - 365, 'YYYYMM'))
  AND {"EXISTS (SELECT 1 FROM complex_search s WHERE s.apt_seq = c.apt_seq AND s.idx < 0.01)" if retry_zero else
       f"NOT EXISTS (SELECT 1 FROM complex_search s WHERE s.apt_seq = c.apt_seq AND date_trunc('month', s.fetched_at) = date_trunc('month', {lit(today)}::date))"}
ORDER BY k.households DESC""")
    todo = [(c["apt_seq"], k) for c in cx if (k := keywords(c["apt_name"], c["umd_name"], (c["kapt_name"] or "",)))]
    start, end = window(today)
    done, rc, skipped, streak = 0, 0, 0, 0

    def save(pairs, out):
        vals = [f"({lit(s)}, {lit('|'.join(k))}, {MONTHS}, {out.get(s, {}).get('n', 0)}, {lit(out.get(s, {}).get('avg'))}, "
                f"{lit(out.get(s, {}).get('idx'))}, {lit(today)})" for s, k in pairs]
        db.query("INSERT INTO complex_search (apt_seq, keyword, months, n_months, avg_ratio, idx, fetched_at) VALUES " + ", ".join(vals)
                 + " ON CONFLICT (apt_seq) DO UPDATE SET keyword = EXCLUDED.keyword, months = EXCLUDED.months, n_months = EXCLUDED.n_months, "
                 "avg_ratio = EXCLUDED.avg_ratio, idx = EXCLUDED.idx, fetched_at = EXCLUDED.fetched_at;")

    t0 = clock()
    for i in range(0, min(len(todo), limit * PER_CALL), PER_CALL):
        if minutes and clock() - t0 > minutes * 60:   # 2026-12-16: 11·12월 모두 60분 제한에 걸려 '취소'(실패 알림) → 시간 안에 멈추고 남은 건 다음 날
            print(f"  {minutes:.0f}분 지나 멈춤, 남은 {len(todo) - i}곳은 다음 실행에")
            break
        chunk = todo[i:i + PER_CALL]
        try:
            save(chunk, index(call(body(start, end, list(chunk))), MONTHS))
            done += len(chunk)
            streak = 0
        except QuotaExceeded as e:
            print(f"  호출 한도로 중단: {e}", file=sys.stderr)
            rc = 2
            break
        except ApiError as e:
            if "HTTP 401" in str(e) or "HTTP 403" in str(e):   # 키·권한 오류면 더 부르지 않는다
                print(f"  실패로 중단: {e}", file=sys.stderr)
                rc = 1
                break
            # 2026-10-19 묶음 요청이 'HTTP 400 검색 트렌드 API 호출 오류'로 실패했는데 하나씩은 됐다 → 단지별로 다시, 안 되는 단지는 건너뜀
            for one in chunk:
                try:
                    save([one], index(call(body(start, end, [one])), MONTHS))
                    done += 1
                    streak = 0
                except ApiError as e1:
                    skipped += 1
                    streak += 1
                    print(f"  {one[0]} {one[1][0]}: 건너뜀 {str(e1)[:80]}", file=sys.stderr)
            if streak >= 12:
                print("  연속 실패 12번, 중단", file=sys.stderr)
                rc = 1
                break
        time.sleep(0.2)
    print(f"  대상 {len(todo)}곳(이름이 짧아 뺀 곳 {len(cx) - len(todo)}) 중 이번 {done}곳, 건너뜀 {skipped}, 기간 {start}~{end}")
    return rc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=2000, help="요청 수 (API HUB 월 50,000)")
    ap.add_argument("--retry-zero", action="store_true", help="지수가 거의 0 인 단지만 새 검색어 규칙으로 다시")
    ap.add_argument("--minutes", type=float, default=0, help="이 시간(분)이 지나면 멈춤(남은 단지는 다음 실행). 0 = 끝까지")
    ap.add_argument("--db", choices=["api", "psql"])
    a = ap.parse_args(argv)
    try:   # psql 하나를 계속(2026-12-16: 묶음마다 새 접속이 느리고 풀러 한도도 채움)
        return run(connect(a.db, keep=True), a.limit, datetime.now(KST).date(), retry_zero=a.retry_zero, minutes=a.minutes)
    except DbError as e:
        print(f"[searchtrend] 실패: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
