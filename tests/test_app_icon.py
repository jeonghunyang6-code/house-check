"""홈 화면 아이콘: 설정 파일이 가리키는 그림이 실제로 있고 크기가 맞는지, 머리 태그가 있는지."""
import json
import struct
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"


def png_size(p):
    b = p.read_bytes()
    assert b[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", b[16:24])


def test_manifest_icons_exist():
    m = json.loads((WEB / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert m["display"] == "standalone" and m["start_url"] == "/"
    for i in m["icons"]:
        w, h = map(int, i["sizes"].split("x"))
        assert png_size(WEB / i["src"].lstrip("/")) == (w, h)
    assert png_size(WEB / "icon-180.png") == (180, 180)


def test_head_links():
    t = (WEB.parent / "tools/prototype/build_v2.py").read_text(encoding="utf-8")
    assert 'rel="manifest" href="/manifest.webmanifest"' in t and 'rel="apple-touch-icon" href="/icon-180.png"' in t
