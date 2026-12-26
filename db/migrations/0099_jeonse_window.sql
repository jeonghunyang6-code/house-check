-- 역전세·전세가율 근거 (sql/metrics.sql _js, 2026-12-26 사용자 '역전세 표시'). 여러 번 실행해도 된다.
ALTER TABLE complex_metrics ADD COLUMN IF NOT EXISTS jeonse_months INTEGER;  -- 새 전세 계약을 몇 달치로 봤나(2, 3건 미만이면 6). 새 계약이 없어 갱신까지 넣었으면 NULL
ALTER TABLE complex_metrics ADD COLUMN IF NOT EXISTS jeonse_excl   INTEGER;  -- 공공임대로 추정해 뺀 새 계약 수
