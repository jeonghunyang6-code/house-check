"""유튜브 채널 영상의 메타데이터와 한국어 자막을 수집해 타임스탬프 단위 텍스트로 저장한다.

출처 추적이 목적이므로 모든 문장은 (video_id, 시작초)로 원본 위치를 되짚을 수 있게 남긴다.

사용법:
    python -m tools.insight_crawler.crawl                       # 기본 채널(@thewriter-song) 전체
    python -m tools.insight_crawler.crawl --limit 5             # 최신 5개만
    python -m tools.insight_crawler.crawl --url https://www.youtube.com/watch?v=XXXX

출력 (data/raw/는 .gitignore 대상):
    data/raw/youtube/<video_id>.ko.vtt        원본 자막
    data/raw/youtube/<video_id>.info.json     원본 메타데이터
    data/raw/transcripts/<video_id>.json      정제된 타임스탬프 텍스트
    data/raw/transcripts/index.csv            영상 목록
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .vtt import parse_vtt

CHANNEL = "https://www.youtube.com/@thewriter-song"
DEFAULT_URLS = [f"{CHANNEL}/videos", f"{CHANNEL}/streams"]  # 쇼츠는 본편 발췌가 많아 기본 제외
ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw" / "youtube"
OUT_DIR = ROOT / "data" / "raw" / "transcripts"


def _list_ids(ydl, url: str, limit: int | None) -> list[str]:
    info = ydl.extract_info(url, download=False, process=False)
    if info.get("_type") != "playlist":
        return [info["id"]]
    ids = [e["id"] for e in info.get("entries") or [] if e]
    return ids[:limit] if limit else ids


def download(urls: list[str], limit: int | None) -> None:
    import yt_dlp

    opts = {
        "skip_download": True,
        "writesubtitles": True,          # 업로더가 직접 올린 자막 우선
        "writeautomaticsub": True,       # 없으면 자동 생성 자막
        "subtitleslangs": ["ko"],
        "subtitlesformat": "vtt",
        "writeinfojson": True,
        "outtmpl": str(RAW_DIR / "%(id)s.%(ext)s"),
        "ignoreerrors": True,            # 실패한 영상은 다음 실행 때 다시 시도
        "extractor_retries": 3,
        "sleep_interval_requests": 1,
        "sleep_interval_subtitles": 2,
        "sleep_interval": 3,             # 연속 요청 시 봇 확인(Sign in) 차단 완화
        "max_sleep_interval": 8,
        "ignore_no_formats_error": True, # 자막만 필요하므로 영상 포맷 오류는 무시
        "js_runtimes": {"node": {}},
    }
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    # skip_download 모드에서는 download_archive가 기록되지 않으므로 받아둔 메타데이터로 직접 건너뛴다
    # 2026-12-13: 로봇 확인으로 막힌 영상도 자막 없는 info.json 이 남아 다음 실행에서 건너뛰던 것 → 자막(vtt)이 있거나
    # 정상 응답(영상 포맷 목록이 있음 = 원래 자막 없는 영상)일 때만 받은 것으로 본다
    def _done(p: Path) -> bool:
        vid = p.name.removesuffix(".info.json")
        if any(RAW_DIR.glob(f"{vid}*.vtt")):
            return True
        try:
            t = OUT_DIR / f"{vid}.json"   # PC 에서 받아 정제만 옮겨 온 경우
            return bool(json.loads(p.read_text(encoding="utf-8")).get("formats")) or (
                t.exists() and bool(json.loads(t.read_text(encoding="utf-8")).get("segments")))
        except (OSError, ValueError):
            return False
    done = {p.name.removesuffix(".info.json") for p in RAW_DIR.glob("*.info.json") if _done(p)}
    with yt_dlp.YoutubeDL({**opts, "extract_flat": "in_playlist", "quiet": True}) as lister:
        ids = [i for url in urls for i in _list_ids(lister, url, limit)]
    todo = [i for i in dict.fromkeys(ids) if i not in done]
    print(f"listed {len(ids)}, already have {len(ids) - len(todo)}, fetching {len(todo)}")
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([f"https://www.youtube.com/watch?v={i}" for i in todo])


def build_transcripts() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for info_path in sorted(RAW_DIR.glob("*.info.json")):
        info = json.loads(info_path.read_text(encoding="utf-8"))
        if info.get("_type") == "playlist":
            continue
        vid = info["id"]
        vtt_path = RAW_DIR / f"{vid}.ko.vtt"
        segments = parse_vtt(vtt_path.read_text(encoding="utf-8")) if vtt_path.exists() else []
        old = OUT_DIR / f"{vid}.json"
        if not segments and old.exists():   # 2026-12-13: vtt 없이(PC 에서 정제본만 옮겨 옴·로봇 확인) 다시 돌려 자막을 빈 것으로 덮던 것 막음
            try:
                segments = json.loads(old.read_text(encoding="utf-8")).get("segments") or []
            except ValueError:
                pass
        record = {
            "video_id": vid,
            "url": f"https://www.youtube.com/watch?v={vid}",
            "title": info.get("title"),
            "channel": info.get("channel"),
            "upload_date": info.get("upload_date"),
            "duration": info.get("duration"),
            "description": info.get("description"),
            "caption_kind": "manual" if "ko" in (info.get("subtitles") or {}) else "auto",
            "segments": segments,
        }
        (OUT_DIR / f"{vid}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        rows.append([vid, record["upload_date"], record["title"], len(segments), record["url"]])

    with (OUT_DIR / "index.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["video_id", "upload_date", "title", "segments", "url"])
        w.writerows(sorted(rows, key=lambda r: r[1] or "", reverse=True))
    return len(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", action="append", help="채널 또는 영상 URL (여러 번 지정 가능)")
    ap.add_argument("--limit", type=int, help="탭별 최신 N개만")
    ap.add_argument("--shorts", action="store_true", help="쇼츠 탭도 포함")
    ap.add_argument("--skip-download", action="store_true", help="이미 받은 파일로 정제만 다시 실행")
    args = ap.parse_args()

    if not args.skip_download:
        urls = args.url or DEFAULT_URLS + ([f"{CHANNEL}/shorts"] if args.shorts else [])
        download(urls, args.limit)
    n = build_transcripts()
    print(f"transcripts: {n} videos -> {OUT_DIR}")


if __name__ == "__main__":
    main()
