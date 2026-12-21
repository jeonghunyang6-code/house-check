-- 잠금 빠진 곳 막기 (2026-12-21 전체 점검, 사용자 '잠금과 수집부터 올려줘').
-- Supabase 는 public 스키마의 새 표·뷰에 anon·authenticated 권한을 자동으로 준다. RLS 를 안 켠 표는 공개 키만 있으면 읽고 고칠 수 있었다.
-- 정책은 만들지 않는다 = anon·authenticated 는 0행. 수집·화면 서버는 postgres(BYPASSRLS)라 영향 없음.
-- 뷰는 만든 사람(postgres) 권한으로 읽어 표의 RLS 를 건너뛴다 → security_invoker 로 부른 사람 권한을 따르게.
-- 앞으로 표·뷰를 만들 땐 같은 파일에 넣는다: tests/test_db_lock.py 가 막는다. (뷰를 CREATE OR REPLACE 로 다시 만들면 이 설정이 풀리니 WITH 로 같이)
BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE dong_grade ENABLE ROW LEVEL SECURITY;
ALTER TABLE b5_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE deal_anchor ENABLE ROW LEVEL SECURITY;
ALTER TABLE deal_region_month ENABLE ROW LEVEL SECURITY;
ALTER TABLE elem_school ENABLE ROW LEVEL SECURITY;
ALTER TABLE redev_stage_hist ENABLE ROW LEVEL SECURITY;
ALTER VIEW complex_rebuild SET (security_invoker = true);
ALTER VIEW complex_region_phase SET (security_invoker = true);
ALTER VIEW complex_successor SET (security_invoker = true);
ALTER VIEW deal_bulk_days SET (security_invoker = true);
COMMIT;
