from datetime import date

from collector.policy import EVENTS, GG12, SEOUL, ZONES, zones_for
from collector.regions import REGIONS


def test_codes_are_ours():
    assert sorted(SEOUL) == sorted(c for c in REGIONS if c.startswith("11"))
    assert all(c in REGIONS for z in ZONES for c in z.region_codes)
    assert len(GG12) == 12 and all(REGIONS[c].startswith("경기") for c in GG12)
    assert all(z.start is None or z.end is None or z.start <= z.end for z in ZONES)
    assert all(z.source.startswith("https://") for z in ZONES) and all(e[3].startswith("https://") for e in EVENTS)


def test_zones_for():
    up = (date(2020, 1, 1), date(2022, 1, 31))
    assert [z.note[:9] for z in zones_for("11680", "대치동", *up, kind="토허")] == ["국제교류복합지구 "]
    assert zones_for("11680", "개포동", *up, kind="토허") == []                       # 2025-03 전에는 동 단위
    assert len(zones_for("11680", "개포동", date(2025, 4, 1), date(2025, 4, 1), kind="토허")) == 1
    assert zones_for("11710", "가락동", *up, kind="토허") == []                       # 헬리오시티는 잠실동이 아님
    assert zones_for("11470", "목동", *up, kind="토허")[0].scope == "part"
    assert zones_for("41117", "영통동", date(2025, 10, 19), date(2025, 10, 19), kind="토허") == []
    assert len(zones_for("41117", "영통동", date(2025, 10, 20), date(2025, 10, 20), kind="토허")) == 1
    # 규제지역: 마포는 2023-01-05 해제, 2025-10-16 재지정
    assert zones_for("11440", None, date(2023, 6, 1), date(2025, 10, 15), kind="규제지역") == []
    assert len(zones_for("11440", None, date(2022, 1, 1), date(2022, 1, 1), kind="규제지역")) == 1


def test_loan_events_and_regulated_now():
    from collector.policy import DTN3, LOAN_RULES, regulated_now
    assert sum(1 for e in EVENTS if e[1] == "대출") == 14   # 2026-12-12 2026년 발표 5건 · 12-30 DSR 소득 산정 예고 1건 · 12-31 비거주 1주택자 전세대출 시행 1건
    assert len({(d, k) for d, k, _, _ in EVENTS}) == len(EVENTS)      # policy_events 기본키 (날짜, 종류)
    now = regulated_now(date(2026, 10, 18))
    assert set(SEOUL) | set(GG12) | set(DTN3) == set(now)            # 10·15 서울 전역 + 경기 12곳, 2026-07 동탄·기흥·구리
    assert "11440" not in regulated_now(date(2024, 6, 1)) and "11680" in regulated_now(date(2024, 6, 1))
    assert LOAN_RULES["ltv"]["규제지역"] == 0.4 and LOAN_RULES["price_caps"][0] == (150000, 60000)


def test_projects():
    from collector.projects import PROJECTS, STATUS_ORDER, projects_for
    assert all(c in REGIONS for p in PROJECTS for c in p.region_codes)
    assert all(p.status in STATUS_ORDER and p.source.startswith("https://") for p in PROJECTS)
    assert len({p.name for p in PROJECTS}) == len(PROJECTS)
    st = [p.status for p in projects_for("11680")]
    assert st == sorted(st, key=STATUS_ORDER.index) and "확정" in st      # 강남: GTX-A·C, 위례신사선


def test_upcoming():
    from collector.policy import UPCOMING, upcoming
    assert all(u[3].startswith("https://") for u in UPCOMING)
    got = upcoming(date(2026, 10, 25))
    assert [u[0] for u in got] == [date(2026, 12, 31), date(2027, 1, 25)]   # 120일 안만(강남3구 토허 + DSR 소득 산정). 스트레스 DSR 기한은 2026-12-31 에 2027-06-30 으로 옮김. 서울 전역 토허는 2026-12-18 에 2027-06-30 으로 연장
    assert [u[0] for u in upcoming(date(2027, 1, 26))] == [date(2027, 4, 30)]      # 공시가격 확정(CALENDAR)
    assert [u[0] for u in upcoming(date(2027, 5, 1))] == [date(2027, 6, 1)] + [date(2027, 6, 30)] * 2
    from collector.deadline import watch_of
    from collector.policy import CALENDAR
    assert all(watch_of(t) is None for _, _, t, _ in CALENDAR)                      # 날짜만 있는 일정은 마감일 감시 대상이 아님


def test_calculator_rule_matches_loan_rules():
    """시안 계산기 RULE(template_v2.html)과 LOAN_RULES 가 어긋나면 실패(2026-12-11: 정책을 한쪽만 고치는 것 막기)."""
    import re
    from pathlib import Path
    from collector.policy import LOAN_RULES
    t = (Path(__file__).parent.parent / "tools/prototype/template_v2.html").read_text(encoding="utf-8")
    m = re.search(r"const RULE = \{[^\n]*cap: \(p\) => p <= (\d+) \? (\d+) : p <= (\d+) \? (\d+) : (\d+), ltv: \(reg\) => reg \? ([\d.]+) : ([\d.]+), ltvFirst: ([\d.]+)", t)
    assert m, "template RULE 모양이 바뀜"
    (p1, c1), (p2, c2), (_, c3) = LOAN_RULES["price_caps"]
    assert tuple(int(x) for x in m.groups()[:5]) == (p1, c1, p2, c2, c3)
    ltv = LOAN_RULES["ltv"]
    assert tuple(float(x) for x in m.groups()[5:]) == (ltv["규제지역"], ltv["그 밖 수도권"], ltv["생애최초"])


def _tpl():
    from pathlib import Path
    return (Path(__file__).parent.parent / "tools/prototype/template_v2.html").read_text(encoding="utf-8")


def test_calc_effect_complete():
    """2026-12-12: 2025년부터의 대출·세금 사건은 계산기 영향(CALC_EFFECT)을 빠짐없이 — 화면 경고가 무관한 발표로 늘 떠 있던 것 막기."""
    from collector.policy import CALC_EFFECT
    keys = {(d, k) for d, k, _, _ in EVENTS}
    need = {(d, k) for d, k, _, _ in EVENTS if k in ("대출", "세금") and d >= date(2025, 1, 1)}
    assert need <= set(CALC_EFFECT), sorted(need - set(CALC_EFFECT))
    assert set(CALC_EFFECT) <= keys and all(v[0] in ("calc", "none") and v[1] for v in CALC_EFFECT.values())


def test_calculator_covers_and_numbers():
    """화면 RULE.covers(계산에 넣은 사건)는 'calc' 사건이어야 하고, RULE.from = LOAN_RULES 기준일, 취득세 감면·DSR 숫자는 LOAN_RULES 와 같아야."""
    import re
    from collector.policy import CALC_EFFECT, LOAN_RULES
    t = _tpl()
    m = re.search(r"const RULE = \{ name: '[^']*', from: '([\d-]+)'", t)
    assert m and m.group(1) == LOAN_RULES["asof"].isoformat()
    cov = re.search(r"covers: \[([^\]]*)\]", t)
    assert cov, "RULE.covers 없음"
    for key in re.findall(r"'([\d-]+)\|([^']+)'", cov.group(1)):
        assert CALC_EFFECT.get((date.fromisoformat(key[0]), key[1]), ("",))[0] == "calc", key
    ft = LOAN_RULES["first_tax"]
    m = re.search(r"FIRST_MAX: (\d+), FIRST_OFF: (\d+)", t)
    assert m and (int(m.group(1)), int(m.group(2))) == (ft["max_price"], ft["off"])
    m = re.search(r"FIRST_OFF_Y: (\d+)", t)
    assert m and int(m.group(1)) == ft["off_young"]
    m = re.search(r"DSR: \{ LIMIT: ([\d.]+), STRESS: ([\d.]+), RATIO: \{ var: ([\d.]+), mix: ([\d.]+), cyc: ([\d.]+) \}, OTHER_STRESS: ([\d.]+)", t)
    if m:   # DSR 계산이 화면에 있을 때만(2026-12-12 보류 중)
        d = LOAN_RULES["dsr"]
        assert tuple(float(x) for x in m.groups()) == (d["limit"], d["stress"], d["ratio"]["var"], d["ratio"]["mix"], d["ratio"]["cyc"], d["other_stress"])


def test_policy_titles_short():
    """정책 목록 제목은 짧은 이름(PSHORT)이나 첫 쉼표·괄호·쌍점 앞까지(24자 넘으면 자름) — 2026-12-18 한 건만 본문처럼 길었음.
    화면 pShort 와 같은 규칙으로, 짧은 이름이 없는데 잘려서 '…'로 끝나는 사건이 생기면 PSHORT 에 이름을 넣으라고 실패."""
    import re
    from pathlib import Path
    from collector.policy import EVENTS
    html = Path(__file__).resolve().parents[1].joinpath("tools/prototype/template_v2.html").read_text(encoding="utf-8")
    block = html[html.index("const PSHORT = {"):html.index("};", html.index("const PSHORT = {"))]
    short = dict(re.findall(r"'(\d{4}-\d\d-\d\d\|[^']+)': '([^']+)'", block))
    assert "const pShort" in html and "${pShort(p)}" in html
    for d, k, title, _ in EVENTS:
        key = f"{d}|{k}"
        t = short.get(key) or re.split(r"[:(,]", title)[0].strip()
        assert len(t) <= 24, (key, t)


def test_dsr_income_average_rule():
    """화면 Calc.incOk = 2027-01-25 시행 예정 소득 산정: 20% 초과 2년 평균, 30% 초과 2년·3년 평균 중 낮은 것, 줄면 최근 1년. 숫자는 지어낸 것."""
    import json
    import re
    import shutil
    import subprocess

    import pytest
    if not shutil.which("node"):
        pytest.skip("node 없음")
    t = _tpl()
    body = re.search(r"^  (incOk\(a, b, c\) \{.*\}),$", t, re.M).group(1)
    cases = [[4500, 4000, 3900], [5000, 4000, 3000], [6500, 4500, 4000], [6500, 4500, 0], [3000, 6500, 4500], [5000, 0, 0], [6000, 4000, 9000]]
    got = json.loads(subprocess.run(["node", "-e", f"const o={{{body}}};console.log(JSON.stringify({json.dumps(cases)}.map(c=>o.incOk(...c))))"],
                                    capture_output=True, text=True, check=True, timeout=30).stdout)
    assert got == [[4500, 1], [4500, 2], [5000, 3], [5500, 2], [3000, 1], [5000, 1], [5000, 2]]


def test_other_loan_left():
    """갈아탈 때 남은 그 밖의 대출(Calc.left): 원리금 균등·원금 균등·만기 일시, 만기 뒤 0. 1억·5%·10년."""
    import json
    import re
    import shutil
    import subprocess

    import pytest
    if not shutil.which("node"):
        pytest.skip("node 없음")
    body = re.search(r"^  (left\(amt, rate, yrs, how, k\) \{.*?^  \}),$", _tpl(), re.M | re.S).group(1)
    js = f"const o={{{body}}};console.log(JSON.stringify([['equal',0],['equal',36],['principal',36],['bullet',36],['equal',120],['bullet',120]].map(([h,k])=>Math.round(o.left(10000,5,10,h,k)))))"
    got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, timeout=30).stdout)
    assert got == [10000, 7504, 7000, 10000, 0, 0]
