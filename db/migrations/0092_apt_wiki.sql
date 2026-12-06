-- 아파트위키(apt.wiki) 문서 연결 (jobs/aptwiki.py, 2026-12-06 사용자: 단지 상세에 '아파트위키 ↗' 링크).
-- 단지 → 위키 문서 이름. 본문은 저장하지 않는다(링크만). 매달 통째로 다시 만든다
CREATE TABLE IF NOT EXISTS apt_wiki (
  apt_seq     TEXT PRIMARY KEY,
  title       TEXT NOT NULL,
  how         TEXT NOT NULL,          -- same·order·umd·contain (collector/aptwiki.py)
  checked_on  DATE NOT NULL DEFAULT current_date
);
ALTER TABLE apt_wiki ENABLE ROW LEVEL SECURITY;
