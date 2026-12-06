"""아파트위키(apt.wiki) 문서 연결 (2026-12-06 사용자 시안).

리치고 운영사(데이터노우즈)가 만든 단지 위키. 단지 상세에 '아파트위키 ↗' 링크만 단다(본문은 가져오지 않음:
이용 조건 미확인, 고덕래미안힐스테이트 문서에 고덕그라시움 재건축 경과가 섞여 있는 등 사실 오류 있음 → 출처로 쓰지 않음).

- 문서 주소 = https://apt.wiki/wiki/<이름>, 이름은 단지명에서 띄어쓰기를 뺀 꼴(국토부 이름과 다를 때가 많음)
- 지역 페이지 /region/<시도>/<시군구> 의 JSON-LD ItemList 에 그 시군구 문서 이름이 다 있다 → 시군구 안에서만 맞춘다
- robots.txt: /api/·편집·기록만 막음. 사이트맵(sitemap-core.xml)에 지역 페이지 목록. 1초 간격, 403·429면 멈춤(CLAUDE.md)

맞추기(같은 시군구 안, 후보가 정확히 하나일 때만):
  1 같음: 띄어쓰기·괄호 기호·'아파트'·'주상복합'·'도시형' 빼고, 이편한세상→e편한세상, 엔에이치에프 뺌
  2 글자 순서만 다름: 래미안힐스테이트고덕 ↔ 고덕래미안힐스테이트
  3 동 이름 붙임: 현대(길동) ↔ 길동현대
  4 포함: 롯데캐슬퍼스트 ⊂ 강동롯데캐슬퍼스트 (짧은 쪽 🔧 5글자 이상, 남는 글자에 숫자 있으면 안 함)
  위키 문서 하나에 우리 단지가 여럿 붙으면 그 문서는 모두 뺀다(동명 단지 오연결 방지)
"""

from __future__ import annotations

import json
import re
from typing import Iterable

BASE = 'https://apt.wiki'
MIN_CONTAIN = 5

_LD = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.S)


def norm(s: str | None) -> str:
    s = (s or '').lower()
    s = s.replace('이편한세상', 'e편한세상').replace('엔에이치에프', '')
    for w in ('주상복합', '도시형', '아파트'):
        s = s.replace(w, '')
    return re.sub(r'[\s()\[\]（）\-·.,&~]', '', s)


def region_titles(html: str) -> list[str]:
    """지역 페이지 HTML → 그 시군구 위키 문서 이름들(JSON-LD ItemList)."""
    out: list[str] = []
    for blob in _LD.findall(html):
        try:
            d = json.loads(blob)
        except ValueError:
            continue
        for x in (d if isinstance(d, list) else [d]):
            if isinstance(x, dict) and x.get('@type') == 'ItemList':
                out += [i['name'] for i in x.get('itemListElement', []) if isinstance(i, dict) and i.get('name')]
    if not out:   # JSON-LD 가 깨졌으면 문자열에서
        out = re.findall(r'"@type":"ListItem","position":\d+,"url":"[^"]+","name":"([^"]+)"', html)
    return sorted(set(out))


def region_paths(sitemap_xml: str) -> list[str]:
    """사이트맵 → '/region/<시도>/<시군구>' (시도만 있는 줄은 뺌). URL 인코딩 그대로."""
    return sorted({m for m in re.findall(r'<loc>https://apt\.wiki(/region/[^<]+)</loc>', sitemap_xml) if m.count('/') == 3})


def _cands(name: str, umd: str | None, titles: list[str]) -> tuple[list[str], str]:
    o = norm(name)
    if not o:
        return [], ''
    c = [t for t in titles if norm(t) == o]
    if c:
        return c, 'same'
    c = [t for t in titles if sorted(norm(t)) == sorted(o)]
    if c:
        return c, 'order'
    u = norm(re.sub(r'(동|읍|면|리)$', '', umd or ''))
    if u:
        c = [t for t in titles if norm(t) in (u + o, u + '동' + o)]
        if c:
            return c, 'umd'
    def _contain(t: str) -> bool:
        n = norm(t)
        if min(len(o), len(n)) < MIN_CONTAIN or not (o in n or n in o):
            return False
        rest = (n.replace(o, '', 1) if o in n else o.replace(n, '', 1))
        return not re.search(r'\d', rest)   # 남는 글자에 숫자가 있으면 다른 차수·동(SM해그린12차 ≠ SM해그린)
    c = [t for t in titles if _contain(t)]
    return c, 'contain'


def match(ours: Iterable[dict], titles: list[str]) -> dict[str, tuple[str, str]]:
    """ours: [{apt_seq, apt_name, umd_name}] 한 시군구. → {apt_seq: (위키 이름, 방법)}"""
    hit: dict[str, tuple[str, str]] = {}
    for r in ours:
        c, how = _cands(r.get('apt_name'), r.get('umd_name'), titles)
        if len(c) == 1:
            hit[r['apt_seq']] = (c[0], how)
    used: dict[str, int] = {}
    for t, _ in hit.values():
        used[t] = used.get(t, 0) + 1
    return {k: v for k, v in hit.items() if used[v[0]] == 1}
