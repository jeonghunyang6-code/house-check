-- 공동주택 공시가격 단지·면적군 요약 (jobs/gongsi.py, 2026-12-04 사용자: 계획 탭 '해마다 내는 세금').
-- 원자료 = 국토교통부_주택 공시가격 정보(공공데이터포털 3073746, 호별, 해마다 1월 1일 기준). 면적군 = floor(전용면적)
CREATE TABLE IF NOT EXISTS complex_gongsi (
  apt_seq     TEXT NOT NULL,
  area_group  INTEGER NOT NULL,
  year        INTEGER NOT NULL,
  n           INTEGER NOT NULL,   -- 호 수
  med_10k     INTEGER NOT NULL,   -- 공시가격 중앙값(만원)
  min_10k     INTEGER NOT NULL,
  max_10k     INTEGER NOT NULL,
  PRIMARY KEY (apt_seq, area_group, year)
);
ALTER TABLE complex_gongsi ENABLE ROW LEVEL SECURITY;
