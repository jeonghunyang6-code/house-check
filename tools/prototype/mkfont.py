"""PC 화면 글꼴 만들기: Pretendard 가변 글꼴에서 쓰는 글자만 추려 web/hc-sans-kr.woff2 로 저장(약 300KB).

실행(드묾, 글자가 빠져 보일 때만): npm pack pretendard@1.3.9 를 풀고
  pip install fonttools brotli
  python tools/prototype/mkfont.py <PretendardVariable.woff2> <index.html> <data.json> web/hc-sans-kr.woff2
추리는 글자 = KS X 1001 한글 2,350자 + 화면·자료에 나온 글자 + 기호. 원본은 SIL OFL 1.1(Kil Hyung-jin, 예약 이름 Pretendard)
→ 고친 글꼴은 다른 이름(HC Sans KR)으로 두고 저작권·라이선스 글은 글꼴 안에 남긴다."""
import sys
from pathlib import Path
from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

src, html, data, out = sys.argv[1:5]
ks = []
for a in range(0xB0, 0xC9):
    for b in range(0xA1, 0xFF):
        try:
            ks.append(ord(bytes([a, b]).decode("euc-kr")))
        except UnicodeDecodeError:
            pass
text = set(Path(html).read_text(encoding="utf-8")) | set(Path(data).read_text(encoding="utf-8"))
uni = set(ks) | {ord(c) for c in text if ord(c) < 0x10000} | set(range(0x20, 0x7F)) | {ord(c) for c in "·–—’“”←↑→↓↗▲▼▾♥♡＋㎡−"}
font = instancer.instantiateVariableFont(TTFont(src), {"wght": (400, 800)})
opt = subset.Options()
opt.flavor, opt.hinting = "woff2", False
opt.layout_features = ["kern", "tnum", "calt", "ccmp", "locl", "mark", "mkmk"]
opt.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14, 16, 17, 25]
s = subset.Subsetter(opt)
s.populate(unicodes=uni)
s.subset(font)
for n in font["name"].names:
    if n.nameID in (1, 3, 4, 6, 16, 25):
        n.string = "HCSansKR" if n.nameID in (6, 25) else "HC Sans KR"
font.flavor = "woff2"
font.save(out)
print(len(uni), "글자", Path(out).stat().st_size, "바이트")
