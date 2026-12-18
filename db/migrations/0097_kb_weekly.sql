-- KB 주간 매수우위지수 (KB부동산 데이터허브, jobs/kb.py). 2026-12-18 사용자: 커뮤니티 글이 아실(KB 자료)의
-- 매수우위지수로 매수 시점을 잡음 → 사이트에도. 공식 공개 API 가 아니라 데이터허브 화면이 쓰는 주소라 주 2회(목·금) 1회 호출만.
-- 매수우위지수 = 100 + 매수자 많음 % − 매도자 많음 % (KB 데이터허브 이용가이드 2023-07). 응답 한 번에 2003-07~ 전체 주간 시계열.
CREATE TABLE IF NOT EXISTS kb_weekly (
  series     TEXT NOT NULL,           -- 'buyer' = 매수우위지수
  region     TEXT NOT NULL,           -- KB 지역명 그대로 ('서울', '강남11개구', '강북14개구', '수도권', '경기', '인천', '전국')
  week_date  DATE NOT NULL,           -- KB 기준날짜 (월요일)
  value      NUMERIC(7, 2) NOT NULL,  -- 지수
  more_pct   NUMERIC(6, 2),           -- 매수자 많음 %
  less_pct   NUMERIC(6, 2),           -- 매도자 많음 %
  PRIMARY KEY (series, region, week_date)
);
ALTER TABLE kb_weekly ENABLE ROW LEVEL SECURITY;
