from collector.bldg import atch_pnus, params, recap_row, title_row


def test_params():
    assert params("1168010600", "316") == {"sigunguCd": "11680", "bjdongCd": "10600", "platGbCd": "0", "bun": "0316", "ji": "0000"}
    assert params("1168010600", "12-3")["ji"] == "0003"
    assert params("1168010600", "산12") is None and params("11680", "1") is None and params("1168010600", "") is None


def test_recap_and_title_rows():
    # 2026-10-19 실제 응답(헬리오시티 총괄표제부, 은마는 대지면적·용적률 0)
    r = recap_row([{"platArea": 346570.4, "vlRat": 285.98, "vlRatEstmTotArea": 991121.07, "totArea": 1563379.68, "hhldCnt": 9510, "mainBldCnt": 93}])
    assert (r["src"], r["vl_rat_calc"], r["land_per_hh"], r["hhld"]) == ("recap", 286.0, 36.4, 9510)
    e = recap_row([{"platArea": 0, "vlRat": 0, "vlRatEstmTotArea": 488472.85, "totArea": 528772, "hhldCnt": 4424, "mainBldCnt": 31}])
    assert e["plat_area"] is None and e["vl_rat_calc"] is None and e["land_per_hh"] is None and e["estm_area"] == 488472.85
    assert recap_row([]) is None
    t = title_row([{"mainPurpsCdNm": "공동주택", "platArea": 5000, "vlRat": 0, "vlRatEstmTotArea": 6000, "totArea": 7000, "hhldCnt": 60},
                   {"mainPurpsCdNm": "공동주택", "platArea": 5000, "vlRat": 0, "vlRatEstmTotArea": 4000, "totArea": 5000, "hhldCnt": 40},
                   {"mainPurpsCdNm": "판매시설", "platArea": 9000, "vlRatEstmTotArea": 1000, "hhldCnt": 0}])
    assert (t["src"], t["plat_area"], t["vl_rat_calc"], t["hhld"], t["land_per_hh"], t["main_bld"]) == ("title", 5000, 200.0, 100, 50.0, 2)
    assert title_row([{"mainPurpsCdNm": "판매시설", "hhldCnt": 0}]) is None


def test_absurd_vl_dropped():
    r = recap_row([{"platArea": 10, "vlRat": 123456.7, "vlRatEstmTotArea": 500000, "totArea": 1, "hhldCnt": 5}])
    assert r["vl_rat"] is None and r["vl_rat_calc"] is None and r["plat_area"] == 10


def test_atch_pnus():
    # 2026-10-19 실제 응답 모양(목동신시가지7): 동마다 같은 부속 지번이 되풀이
    it = [{"atchSigunguCd": "11470", "atchBjdongCd": "10200", "atchPlatGbCd": "0", "atchBun": "0925", "atchJi": "0003"},
          {"atchSigunguCd": "11470", "atchBjdongCd": "10200", "atchPlatGbCd": "0", "atchBun": "0926", "atchJi": "0000"},
          {"atchSigunguCd": "11470", "atchBjdongCd": "10200", "atchPlatGbCd": "0", "atchBun": "0925", "atchJi": "0003"},
          {"atchSigunguCd": "11470", "atchBjdongCd": "10200", "atchPlatGbCd": "1", "atchBun": "12", "atchJi": "0"},
          {"atchSigunguCd": " ", "atchBjdongCd": "10200", "atchPlatGbCd": "0", "atchBun": "1", "atchJi": "0"}]
    assert atch_pnus(it) == {"1147010200109250003", "1147010200109260000", "1147010200200120000"}


def test_dong_rows():
    from collector.bldg import dong_key, dong_rows
    assert [dong_key(x) for x in ("제101동", "101동", "101", "가동", " 102 동", "동")] == ["101", "101", "101", "가", "102", "동"]
    items = [
        {"dongNm": "제101동", "mainPurpsCdNm": "공동주택", "grndFlrCnt": "29", "ugrndFlrCnt": "3", "hhldCnt": "112", "heit": "86.5"},
        {"dongNm": "상가동", "mainPurpsCdNm": "제1종근린생활시설", "grndFlrCnt": "2", "hhldCnt": "0"},
        {"dongNm": "102동", "mainPurpsCdNm": "공동주택(아파트)", "grndFlrCnt": "15", "hhldCnt": "28"},
        {"dongNm": "1001동", "mainPurpsCdNm": "공동주택", "grndFlrCnt": "3", "hhldCnt": "6"},
        {"dongNm": "경비실1", "mainPurpsCdNm": "공동주택", "grndFlrCnt": "1", "hhldCnt": "0"},
        {"dongNm": "지하주차장", "mainPurpsCdNm": "공동주택", "grndFlrCnt": "0", "hhldCnt": "0"},
        {"dongNm": "관리동", "mainPurpsCdNm": "공동주택", "grndFlrCnt": "3", "hhldCnt": "0"},
        {"dongNm": "103동", "mainPurpsCdNm": "공동주택", "grndFlrCnt": "20", "hhldCnt": ""},   # 오래된 대장: 세대수 빈칸
    ]
    r = dong_rows(items)
    assert [x["dong"] for x in r] == ["101", "102", "103", "1001"]
    assert r[0] == {"dong": "101", "floors": 29, "ugrnd": 3, "hhld": 112, "height": 86.5}
    assert r[1]["ugrnd"] is None


def test_run_dong_watched_first_and_no_names():
    from datetime import date
    from jobs.bldg import run_dong
    sqls = []

    class Db:
        def query(self, sql):
            sqls.append(sql)
            if "user_state" in sql:
                return [{"k": "v2-watch2", "v": '["41450-298"]'}, {"k": "v2-my2", "v": '"11740-1"'}]
            if "FROM complexes c" in sql:
                return [{"apt_seq": "41450-298", "bjd_code": "4145010800", "jibun": "1"}, {"apt_seq": "x", "bjd_code": "", "jibun": ""}]
            if "complex_dong_done" in sql and sql.lstrip().startswith("SELECT"):
                return [{"n": 2, "found": 1, "left": 5}]
            return []
    rc = run_dong(Db(), 10, date(2026, 12, 6), fetch_dongs=lambda b, j: [{"dong": "101", "floors": 29, "ugrnd": 3, "hhld": 100, "height": None}] if b else None)
    assert rc == 0
    pick = next(s for s in sqls if "FROM complexes c" in s)
    assert "'41450-298', '11740-1'" in pick and "DESC" in pick
    w = next(s for s in sqls if s.startswith("BEGIN"))
    assert "INSERT INTO complex_dong (" in w and "('x', NULL," in w


def test_fetch_dongs_retries_smaller_pages():
    import pytest
    from collector.bldg import fetch_dongs
    from collector.sources.molit import ApiError
    calls = []

    def get(url, p):
        calls.append(p["numOfRows"])
        if p["numOfRows"] == 100:
            raise ApiError("invalid json: ")
        n = p["numOfRows"]
        items = [{"dongNm": f"{100 + (p['pageNo'] - 1) * n + i}동", "hhldCnt": "10", "grndFlrCnt": "15"} for i in range(n)][: max(0, 40 - (p["pageNo"] - 1) * n)]
        return {"response": {"body": {"totalCount": 40, "items": {"item": items}}}}
    r = fetch_dongs("4145010900", "1162", get=get, sleep=lambda s: None)
    assert calls == [100, 30, 30] and len(r) == 40

    def bad(url, p):
        raise ApiError("HTTP 503")
    with pytest.raises(ApiError):
        fetch_dongs("4145010900", "1162", get=bad, sleep=lambda s: None)
