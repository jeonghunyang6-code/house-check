# 송희구 작가 새 영상 정리 (사용자 PC 에서 도는 작업)

클라우드에서는 유튜브가 로봇 확인으로 막아서 사용자 PC 의 house-check 폴더에서 한다(2026-12-13 에 이 방식으로 끝까지 됨). 사용자는 개발자가 아니니 보고는 짧은 한국어로.

1. `git status --short` 로 저장 안 한 변경이 있는지 본다. 있으면 지우거나 덮지 말고 멈춰서 알린다. 없으면 `git fetch origin claude/inspiring-bell-73ixlm` 뒤 거기서 새 브랜치 `claude/song-videos-<오늘 월일>`(이미 있으면 뒤에 -2).
2. CLAUDE.md, docs/HANDOFF.md 의 '송희구 새 영상' 항목, docs/insights/viewpoints.md 전체를 읽고 어디까지 했는지 확인한다. 2026-12-26 기준 마지막 = 2026-12-25 영상(HANDOFF 기록이 더 최근이면 그것). 아직 합치지 않은 `claude/song-videos-*` 브랜치에 더 최근 기록이 있으면 그 뒤부터 하고, 새 브랜치도 그 브랜치에서 만든다.
3. 받기: `.venv/Scripts/python.exe -m pip install -q -U -r tools/insight_crawler/requirements.txt` → `PYTHONUTF8=1 .venv/Scripts/python.exe -m tools.insight_crawler.crawl --limit 20`. `.venv` 가 없으면 `py -3.13 -m venv .venv`(기본 파이썬 3.8 에는 최신 yt-dlp 가 안 깔림).
   **로봇 확인(Sign in to confirm)·403·429 가 나오면 바로 멈추고 알린다.** 쿠키·브라우저 위장·IP 변경은 하지 않는다.
4. 마지막 기록 뒤에 올라온 영상을 자막 있음 / 회원 전용 / 자막 없음으로 나눠 적고, 자막 있는 것은 처음부터 끝까지 읽는다. 새 영상이 없으면 아무것도 바꾸지 말고 "새 영상 없음"으로 끝낸다.
5. 새로운 관점만 viewpoints.md 에 더한다.
   - 형식은 기존 카드 그대로. 영상 제목과 `m:ss` 시점 링크 필수.
   - 이미 있는 내용이면 그 카드에 보충, 어긋나면 쟁점 표, 시황 전망은 '시점 발언'(규칙으로 쓰지 않음).
   - 작가가 숫자로 말한 기준은 따로 알린다. 자동 자막 오인식이 의심되면 그렇게 적는다.
   - 맨 위 출처 표의 범위와 docs/HANDOFF.md 에 어디까지 했는지, 화면에 반영할 만한 후보를 적는다. 파일의 줄바꿈(CRLF)은 그대로 둔다.
6. 새 링크의 영상 번호와 시점이 자막과 맞는지 전부 확인하고 `pytest -q tests` 를 돌린다(없는 패키지는 .venv 에만).
7. viewpoints.md 와 HANDOFF.md 만 커밋해 위 브랜치로만 푸시한다. PC 에 git 작성자 정보가 없으니 `git -c user.name=Claude -c user.email=noreply@anthropic.com commit`(git 설정은 안 바꿈). data/raw 와 자막 원문은 올리지 않는다. 저장소가 공개이므로 사용자의 관심 단지·지역·소득·대출은 적지 않는다.
8. PR, 합치기, 배포, 화면·지표 바꾸기는 하지 않는다. 끝나면 새 카드 / 보충한 카드 / 넘어간 영상과 이유 / 화면 반영 후보를 짧은 표로 알린다.
