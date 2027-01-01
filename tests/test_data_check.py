"""배포 전 자료 점검 (2026-12-26): 판정, 알림 반복, 막음, 로그에 지역 이름이 없는지."""
import json
from datetime import date

from collector import datacheck as C

D = date(2026, 12, 26)


def test_places_block_only_when_many():
    one = C.places([{"k": "a", "name": "공고:", "bad": 1, "total": 1000, "ex": "어느 단지"}, {"k": "b", "name": "x", "bad": 0, "total": 9, "ex": None}])
    assert [p.key for p in one] == ["place:a"] and not one[0].block and "어느 단지" in one[0].text
    assert C.places([{"k": "a", "name": "입주:", "bad": 229, "total": 379, "ex": None}])[0].block     # 12-05 오류 크기
    assert not C.places([{"k": "a", "name": "입주:", "bad": 3, "total": 10, "ex": None}])[0].block    # 줄이 적으면 알리기만


def test_counts_and_screen():
    got = {p.key: p.block for p in C.counts({"ipju": 389, "kb": 7562, "rone": 100, "deals": 0}, {"ipju": 300, "rone": 95})}
    assert got == {"rows:ipju": False, "rows:kb": True}
    t = "D.cand; D['v2_mv']; D.v2_due; D.small"
    got = {p.key: p.block for p in C.screen({"cand": 14000, "v2_mv": 2, "gone_on_purpose": 500, "v2_due": 3, "small": 60}, {"cand": 9000, "v2_due": 0, "small": 20}, t)}
    assert got == {"key:cand": False, "key:v2_mv": True, "key:small": True}


def test_prices_and_index():
    old = {str(i): 1000.0 for i in range(20)}
    assert C.prices(old, {**old, "1": 1090.0}, {}) == []
    p = C.prices(old, {**old, "1": 1200.0}, {"1": "서울 어느구"})[0]
    assert "서울 어느구 +20%" in p.text and not p.block
    assert C.prices(old, {k: 1200.0 for k in old}, {})[0].block
    assert [p.key for p in C.index_jumps([{"k": "sale", "name": "매매", "unit": "%", "n": 0, "mx": 1}, {"k": "jeonse", "name": "전세", "unit": "%", "n": 2, "mx": 9}])] == ["index:jeonse"]


def test_fresh():
    r = lambda last, days: {"k": "x", "name": "부동산원", "last": last, "days": days}
    assert C.fresh([r("2026-12-07", 19)], D) == []
    assert "12월 6일" in C.fresh([r("2026-12-06", 19)], D)[0].text
    assert "비어" in C.fresh([r(None, 19)], D)[0].text


def test_zones_renumbered():
    names = {f"Z{i:04d}": f"동네{i}·옆동{i}" for i in range(100)}
    old = {k: v[:6] for k, v in names.items()}
    assert C.zones(old, names, ["Z0005"], {"Z0005": "동네5·옆동5"}) == []
    shifted = {f"Z{i:04d}": f"동네{99 - i}·옆동" for i in range(100)}
    got = C.zones(old, shifted, ["Z0005"], {"Z0005": "동네5·옆동5"})
    assert {p.key for p in got} == {"picked:moved", "zones"} and all(p.block for p in got)
    assert C.zones({}, {"Z1": "가"}, ["Z9"], {})[0].key == "picked:gone"


def test_plan_repeats_weekly_and_reports_fixed():
    p = C.Problem("old:kb", "KB 멈춤")
    tell, fixed, op = C.plan([p], {}, D)
    assert tell == [p] and not fixed
    tell, fixed, op2 = C.plan([p], op, date(2026, 12, 30))
    assert not tell and op2["old:kb"]["sent"] == "2026-12-26"
    tell, _, op3 = C.plan([p], op2, date(2027, 1, 2))
    assert tell == [p] and op3["old:kb"]["since"] == "2026-12-26"
    assert C.plan([], op3, D)[1:] == (["KB 멈춤"], {})
    assert C.plan([C.Problem("rows:x", "줄음", event=True)], {}, D)[2] == {}      # 비교 문제는 열어 두지 않음


def _run(monkeypatch, found, old, accept=False):
    from jobs import data_check as J
    sent, saved = [], []
    monkeypatch.setattr(J, "_get", lambda db, k: old)
    monkeypatch.setattr(J, "check", lambda db, f, o, t: (found, {"at": t.isoformat(), "rows": {"a": 2}}))
    monkeypatch.setattr(J.T, "send_or_keep", lambda db, t: sent.append(t) or "sent")
    monkeypatch.setattr(J, "save", lambda db, v: saved.append(v))
    return J.run(None, "x", accept, today=D), sent, saved


def test_run_blocks_keeps_old_baseline_and_hides_names(monkeypatch, capsys):
    bad = C.Problem("picked:gone", "고르신 지역 (비밀동네)", block=True)
    rc, sent, saved = _run(monkeypatch, [bad], {"rows": {"a": 9}})
    assert rc == 1 and "지난 화면 그대로" in sent[0] and "비밀동네" in sent[0] and saved[0]["rows"] == {"a": 9}
    out = capsys.readouterr()
    assert "비밀동네" not in out.out + out.err and "picked:gone" in out.out
    rc, sent, _ = _run(monkeypatch, [bad], saved[0])
    assert rc == 1 and not sent                                                   # 같은 날 다시 배포해도 한 번만
    rc, sent, saved = _run(monkeypatch, [bad], {"rows": {"a": 9}}, accept=True)
    assert rc == 0 and saved[0]["rows"] == {"a": 2} and "평소처럼" in sent[0]
    rc, sent, saved = _run(monkeypatch, [], {})
    assert rc == 0 and not sent and saved[0]["open"] == {}


def test_broken_check_does_not_stop_the_site(monkeypatch, capsys):
    from jobs import data_check as J
    sent = []
    monkeypatch.setattr(J, "connect", lambda b: object())
    monkeypatch.setattr(J, "run", lambda *a: (_ for _ in ()).throw(J.DbError("비밀 내용")))
    monkeypatch.setattr(J.T, "send_or_keep", lambda db, t: sent.append(t) or "sent")
    assert J.main(["--dir", "x"]) == 0 and "못 했어요" in sent[0] and "비밀 내용" not in capsys.readouterr().err


def test_screen_keys(tmp_path):
    from jobs.data_check import screen_keys
    for f, d in (("data.json", {"cand": [1, 2], "asof": "x"}), ("data2.json", {"m": {"a": 1}}), ("jq.json", {"1": 1, "2": 2})):
        (tmp_path / f).write_text(json.dumps(d))
    assert screen_keys(str(tmp_path)) == {"cand": 2, "m": 1, "v2_jq": 2}


def test_complex_region_follows_bjd_code():
    from types import SimpleNamespace as N

    from collector.pg_store import _sgg
    assert _sgg(N(bjd_code="1174010500", region_code="11410")) == "11740" and _sgg(N(bjd_code="", region_code="11410")) == "11410"
    assert _sgg(N(bjd_code="9999910500", region_code="11410")) == "11410"


def test_health_line(monkeypatch):
    from jobs import notify as M
    for row, want in (([], "멈췄어요"), ([{"at": "2026-12-20", "n": 0}], "멈췄어요(마지막 12/20)"), ([{"at": "2026-12-25", "n": 0}], "이상 없음"), ([{"at": "2026-12-25", "n": 2}], "2건")):
        monkeypatch.setattr(M, "select", lambda db, q, row=row: row)
        assert want in M.health_line(None, D)


def test_price_check_skips_bulk_sales_and_old_baseline(monkeypatch, tmp_path):
    """2026-12-30: 임대용 새 단지를 통째로 산 거래로 한 구가 +27% 튄 것처럼 알림. 일괄 매매는 빼고, 옛 방식 기준값과는 비교하지 않는다."""
    from collector.volume import not_bulk
    from jobs import data_check as J
    assert not_bulk() in J.PRICE
    monkeypatch.setattr(J, "select", lambda db, q: [{"r": "99999", "p": 1000.0}] if q == J.PRICE else [])
    monkeypatch.setattr(J, "by_address", lambda db: [])
    monkeypatch.setattr(J, "screen_keys", lambda folder: {})
    found, new = J.check(None, str(tmp_path), {"price": {"99999": 1274.0}}, D)
    assert found == [] and new["ppm"] == {"99999": 1000.0} and "price" not in new
    assert [p.key for p in J.check(None, str(tmp_path), {"ppm": {"99999": 1274.0}}, D)[0]] == ["price"]


def test_rent_rows_ignore_monthly_archive(monkeypatch, tmp_path):
    """2027-01-01: 매달 1일 전월세 원본을 파일로 옮긴 것을 '반 토막'으로 보고 배포를 막음. 옮기지 않는 월별 요약으로 세고, 옛 이름 기준값과는 비교하지 않는다."""
    from jobs import data_check as J
    assert "FROM rents " not in J.ROWS and "'rentm'" in J.ROWS
    now = [{"k": "rentm", "n": 65005}]
    monkeypatch.setattr(J, "select", lambda db, q: now if q == J.ROWS else [])
    monkeypatch.setattr(J, "by_address", lambda db: [])
    monkeypatch.setattr(J, "screen_keys", lambda folder: {})
    go = lambda rows: [(p.key, p.block) for p in J.check(None, str(tmp_path), {"rows": rows}, D)[0]]
    assert go({"rents": 90000}) == [] and go({"rentm": 66221}) == []
    assert go({"rentm": 140000}) == [("rows:rentm", True)]      # 진짜로 반 토막이면 여전히 막음
