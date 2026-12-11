-- 새 청약 공고 텔레그램 알림(jobs/notify.py apt_new, 2026-12-11 사용자). 알린 날 또는 알릴 필요 없다고 넘긴 날(임대·접수 끝남)
ALTER TABLE presale ADD COLUMN IF NOT EXISTS tg_sent DATE;
-- 이 칸을 만들 때 이미 사이트(계획 탭)에 보이던 공고는 다시 알리지 않음
UPDATE presale SET tg_sent = (now() AT TIME ZONE 'Asia/Seoul')::date WHERE tg_sent IS NULL AND sched_at IS NOT NULL;
