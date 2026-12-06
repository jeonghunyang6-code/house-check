-- 실거래 동(국토부 aptDong, 등기 뒤 채워짐) — 단지 카드 동별 거래·로열동(2026-12-06 사용자 '리치고 동·층 정보처럼').
-- 매일 수집이 당월·전월·지난 2~11개월(10일 주기)을 다시 받으며 채운다. 2년 지난 보관본(deals_hist)에는 없음
ALTER TABLE deals ADD COLUMN IF NOT EXISTS apt_dong TEXT;
