-- 단지 동별 층수·세대수 (건축물대장 표제부, jobs/bldg.py --dong). 2026-12-06 사용자 '리치고 동·층 정보처럼' 단지 카드.
-- dong 은 '101'·'가'처럼 '제'·'동' 뺀 이름 = 실거래 apt_dong(0093)과 맞추는 열쇠
CREATE TABLE IF NOT EXISTS complex_dong (
  apt_seq  TEXT NOT NULL,
  dong     TEXT NOT NULL,
  floors   INTEGER,          -- 지상 층수
  ugrnd    INTEGER,          -- 지하 층수
  hhld     INTEGER,          -- 세대수
  height   NUMERIC(6, 2),    -- 높이 m
  PRIMARY KEY (apt_seq, dong)
);
ALTER TABLE complex_dong ENABLE ROW LEVEL SECURITY;
-- 받은 단지 표시(동이 0개여도: 대장 못 찾음·산 지번)
CREATE TABLE IF NOT EXISTS complex_dong_done (
  apt_seq     TEXT PRIMARY KEY,
  n_dong      INTEGER,          -- NULL = 지번을 못 읽음
  fetched_at  DATE NOT NULL
);
ALTER TABLE complex_dong_done ENABLE ROW LEVEL SECURITY;
