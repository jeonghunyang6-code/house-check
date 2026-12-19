-- 2026-12-19: Supabase 주간 보안 경고(rls_disabled_in_public, 11-03부터 매주). 0003 과 같은 원칙으로 빠진 표 6개에 RLS 를 켠다.
-- 0017·0018·0019·0075·0077 이 표를 만들면서 RLS 를 켜지 않았다. 정책은 두지 않는다 → anon·authenticated(공개 REST)는 접근 불가,
-- 수집기·웹 API 는 postgres 권한(psql·관리 API·pg)이라 RLS 를 우회해 그대로 읽고 쓴다.
ALTER TABLE dong_grade        ENABLE ROW LEVEL SECURITY;
ALTER TABLE b5_history        ENABLE ROW LEVEL SECURITY;
ALTER TABLE deal_anchor       ENABLE ROW LEVEL SECURITY;
ALTER TABLE deal_region_month ENABLE ROW LEVEL SECURITY;
ALTER TABLE elem_school       ENABLE ROW LEVEL SECURITY;
ALTER TABLE redev_stage_hist  ENABLE ROW LEVEL SECURITY;
