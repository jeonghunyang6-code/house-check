"""상세 탭 '주변 하락 레이스'(2026-12-02 사용자, 리치고 '하락 레이스' 참고).

단지마다 평형(면적군)별로 '최근 3개월 마지막 거래 ÷ 그 거래 앞 2년 최고가 − 1' 을 낸다. 화면이 59㎡·84㎡ 로 보므로 그 언저리
면적군만 남기고 같은 크기끼리 견준다(2026-12-31, 전엔 단지마다 가장 많이 내린 평형 하나라 59 와 84 가 섞였음).
중개·비해제·1~2층 제외(층 모르면 넣음), 300세대 이상·좌표 있는 단지만. 앞 1년 가운데 값의 65% 미만 거래는
지분만 판 신고로 보고 뺀다(2026-12-30, 14억 단지가 6.8억 한 건으로 -51% 로 나오던 것). 🔧 반경 1km 이웃 고르기·순위는 화면에서(공개 data.json v2_race).
한 건 비교라 시세 전체가 내렸다고 단정할 수 없음 → 화면에 그대로 적는다. 🔧 판정 없음
"""

from __future__ import annotations

from datetime import date

RECENT_DAYS = 92     # 최근 3개월
PRIOR_DAYS = 730     # 그 거래 앞 2년
MIN_HH = 300
AREAS = ((55, 65), (80, 89))   # 화면의 59㎡·84㎡ 와 견줄 면적군
ODD_RATIO = 0.65    # 🔧 앞 1년 가운데 값의 이 비율 미만이면 비교에서 뺌(앞 거래 2건 이상일 때)


def sql(today: date) -> str:
    t = today.isoformat()
    return f"""WITH d0 AS (
  SELECT apt_seq, area_group, contract_date, price_10k FROM deals
  WHERE deal_type = '중개' AND NOT is_cancelled AND coalesce(floor, 5) NOT IN (1, 2)
    AND contract_date >= DATE '{t}' - {RECENT_DAYS + PRIOR_DAYS} AND contract_date <= DATE '{t}'),
odd AS (
  SELECT n.apt_seq, n.area_group, n.contract_date, n.price_10k FROM d0 n
  JOIN d0 b ON b.apt_seq = n.apt_seq AND b.area_group = n.area_group AND b.contract_date < n.contract_date AND b.contract_date >= n.contract_date - 365
  WHERE n.contract_date >= DATE '{t}' - {RECENT_DAYS}
  GROUP BY 1, 2, 3, 4 HAVING count(*) >= 2 AND n.price_10k < {ODD_RATIO} * percentile_cont(0.5) WITHIN GROUP (ORDER BY b.price_10k)),
d AS (SELECT * FROM d0 WHERE NOT EXISTS (SELECT 1 FROM odd o WHERE o.apt_seq = d0.apt_seq AND o.area_group = d0.area_group
  AND o.contract_date = d0.contract_date AND o.price_10k = d0.price_10k)),
last AS (
  SELECT DISTINCT ON (apt_seq, area_group) apt_seq, area_group, contract_date ld, price_10k lp FROM d
  WHERE contract_date >= DATE '{t}' - {RECENT_DAYS} ORDER BY apt_seq, area_group, contract_date DESC, price_10k DESC),
hi AS (
  SELECT DISTINCT ON (l.apt_seq, l.area_group) l.apt_seq, l.area_group, l.ld, l.lp, d.price_10k hp, d.contract_date hd
  FROM last l JOIN d ON d.apt_seq = l.apt_seq AND d.area_group = l.area_group AND d.contract_date < l.ld AND d.contract_date >= l.ld - {PRIOR_DAYS}
  ORDER BY l.apt_seq, l.area_group, d.price_10k DESC, d.contract_date DESC)
SELECT h.apt_seq, h.area_group, h.lp, to_char(h.ld, 'YYMMDD') ld, h.hp, to_char(h.hd, 'YYMM') hd
FROM hi h JOIN complexes c USING (apt_seq) LEFT JOIN kapt_complexes k ON k.kapt_code = c.kapt_code
WHERE c.lat IS NOT NULL AND c.lng IS NOT NULL AND coalesce(k.households, 0) >= {MIN_HH}
  AND ({' OR '.join(f'h.area_group BETWEEN {a} AND {b}' for a, b in AREAS)})
ORDER BY h.apt_seq, h.area_group"""


def rows_to_map(rows: list[dict]) -> dict[str, list]:
    """{단지: [[면적군, 변화 %(소수 한 자리), 최고가, 최고가 YYMM, 최근 거래가, 최근 YYMMDD], …]}"""
    out: dict[str, list] = {}
    for r in rows:
        out.setdefault(r["apt_seq"], []).append([int(r["area_group"]), round((int(r["lp"]) / int(r["hp"]) - 1) * 100, 1), int(r["hp"]), r["hd"], int(r["lp"]), r["ld"]])
    return out
