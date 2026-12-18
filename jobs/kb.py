"""KB 주간 매수우위지수 적재 (collector/sources/kb.py → kb_weekly, 0097).

    python -m jobs.kb          # 응답 전체(2003~)를 덮어쓴다. 1회 호출

KB 는 지난 주 값을 고치기도 해서 매번 전체를 덮어쓴다(7개 지역 × 약 1,200주 ≈ 8,300행).
막히면(403·429·연결 끊김) 재시도 없이 실패로 끝난다 → ops 가 알린다.
"""

from __future__ import annotations

import sys

from collector.db import connect, lit
from collector.sources.kb import fetch_buyer
from collector.sources.molit import ApiError

CHUNK = 1000


def main() -> int:
    try:
        weeks = fetch_buyer()
    except ApiError as e:
        print(f"KB 매수우위지수: {e}", file=sys.stderr)
        return 2
    if not weeks:
        print("KB 매수우위지수: 받은 값 없음", file=sys.stderr)
        return 2
    db = connect()
    stmts = ["BEGIN;"]
    for i in range(0, len(weeks), CHUNK):
        vals = ", ".join(f"('buyer', {lit(w.region)}, {lit(w.week_date)}, {lit(w.value)}, {lit(w.more_pct)}, {lit(w.less_pct)})"
                         for w in weeks[i:i + CHUNK])
        stmts.append("INSERT INTO kb_weekly (series, region, week_date, value, more_pct, less_pct) VALUES " + vals +
                     " ON CONFLICT (series, region, week_date) DO UPDATE SET value = EXCLUDED.value,"
                     " more_pct = EXCLUDED.more_pct, less_pct = EXCLUDED.less_pct;")
    stmts.append("COMMIT;")
    db.query("\n".join(stmts))
    last = max(w.week_date for w in weeks)
    seoul = next((w.value for w in weeks if w.region == "서울" and w.week_date == last), None)
    print(f"KB 매수우위지수: {len(weeks)}행 저장, 마지막 주 {last} 서울 {seoul}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
