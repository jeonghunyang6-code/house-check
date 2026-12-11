-- 청약 일정(2026-12-11 사용자 15번): 모집공고 접수·발표 날짜, 공고 링크, 59형 분양가, 생애최초·특별공급 세대.
-- jobs/presale.py --recent 가 매일 최근 공고만 채운다. 빈 칸 추가라 표를 다시 쓰지 않는다(DB 용량).
ALTER TABLE presale
  ADD COLUMN IF NOT EXISTS sp_start DATE, ADD COLUMN IF NOT EXISTS sp_end DATE,          -- 특별공급 접수
  ADD COLUMN IF NOT EXISTS r1_start DATE, ADD COLUMN IF NOT EXISTS r1_end DATE,          -- 1순위(해당 지역) 접수
  ADD COLUMN IF NOT EXISTS rcept_start DATE, ADD COLUMN IF NOT EXISTS rcept_end DATE,    -- 청약 접수 전체
  ADD COLUMN IF NOT EXISTS win_date DATE,                                                -- 당첨자 발표
  ADD COLUMN IF NOT EXISTS ct_start DATE, ADD COLUMN IF NOT EXISTS ct_end DATE,          -- 계약
  ADD COLUMN IF NOT EXISTS url TEXT, ADD COLUMN IF NOT EXISTS dtl_type TEXT, ADD COLUMN IF NOT EXISTS rent_type TEXT,
  ADD COLUMN IF NOT EXISTS price59_10k INTEGER, ADD COLUMN IF NOT EXISTS lfe_first INTEGER, ADD COLUMN IF NOT EXISTS sp_total INTEGER,
  ADD COLUMN IF NOT EXISTS sched_at DATE;                                                -- 일정 받은 날
