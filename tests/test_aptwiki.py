from collector import aptwiki as w


def test_norm():
    assert w.norm('미사강변 골든 센트로') == '미사강변골든센트로'
    assert w.norm('이편한세상미사') == w.norm('e편한세상미사')
    assert w.norm('한솔리치빌(1단지)') == w.norm('한솔리치빌1단지')
    assert w.norm('다성이즈빌(387-4,주상복합)') == w.norm('다성이즈빌(387-4)')


def test_match_rules():
    titles = ['고덕래미안힐스테이트', '강동롯데캐슬퍼스트', '미사강변골든센트로', '길동현대', '한솔리치빌1단지', '한솔리치빌2단지', '성원', 'SM해그린']
    ours = [
        {'apt_seq': 'a', 'apt_name': '래미안힐스테이트고덕', 'umd_name': '고덕동'},
        {'apt_seq': 'b', 'apt_name': '롯데캐슬퍼스트', 'umd_name': '암사동'},
        {'apt_seq': 'c', 'apt_name': '미사강변 골든 센트로', 'umd_name': '망월동'},
        {'apt_seq': 'd', 'apt_name': '현대', 'umd_name': '길동'},
        {'apt_seq': 'e', 'apt_name': '한솔리치빌(1단지)', 'umd_name': '덕풍동'},
        {'apt_seq': 'f', 'apt_name': '성원', 'umd_name': '천호동'},
        {'apt_seq': 'g', 'apt_name': '성원', 'umd_name': '길동'},   # 동명 → 둘 다 뺌
        {'apt_seq': 'h', 'apt_name': '없는단지이름', 'umd_name': '길동'},
        {'apt_seq': 'i', 'apt_name': 'SM해그린12차', 'umd_name': '천호동'},   # 차수 다름 → 안 붙임
    ]
    m = w.match(ours, titles)
    assert m['a'] == ('고덕래미안힐스테이트', 'order')
    assert m['b'] == ('강동롯데캐슬퍼스트', 'contain')
    assert m['c'] == ('미사강변골든센트로', 'same')
    assert m['d'] == ('길동현대', 'umd')
    assert m['e'][0] == '한솔리치빌1단지'
    assert 'f' not in m and 'g' not in m and 'h' not in m and 'i' not in m


def test_region_parsing():
    html = '<script type="application/ld+json">{"@context":"https://schema.org","@type":"ItemList","itemListElement":[{"@type":"ListItem","position":1,"url":"https://apt.wiki/wiki/x","name":"고덕그라시움"}]}</script>'
    assert w.region_titles(html) == ['고덕그라시움']
    xml = '<loc>https://apt.wiki/region/%EC%84%9C%EC%9A%B8</loc><loc>https://apt.wiki/region/%EC%84%9C%EC%9A%B8/%EA%B0%95%EB%8F%99%EA%B5%AC</loc><loc>https://apt.wiki/wiki/a</loc>'
    assert w.region_paths(xml) == ['/region/%EC%84%9C%EC%9A%B8/%EA%B0%95%EB%8F%99%EA%B5%AC']


def test_job_codes_and_build():
    from jobs import aptwiki as job
    assert job.codes_for('/region/%EA%B2%BD%EA%B8%B0/%ED%95%98%EB%82%A8%EC%8B%9C') == ['41450']
    assert set(job.codes_for('/region/경기/수원시')) == {'41111', '41113', '41115', '41117'}
    assert job.codes_for('/region/인천/동구') == []   # 2026 개편 전 이름 → 붙이지 않음

    pages = {
        'https://apt.wiki/sitemap-core.xml': '<loc>https://apt.wiki/region/서울/강동구</loc><loc>https://apt.wiki/region/인천/동구</loc>',
        'https://apt.wiki/region/서울/강동구': '<script type="application/ld+json">{"@type":"ItemList","itemListElement":[{"name":"고덕래미안힐스테이트"},{"name":"고덕그라시움"}]}</script>',
    }

    class Db:
        def query(self, sql):
            return [{'apt_seq': '11740-4214', 'apt_name': '래미안힐스테이트고덕', 'region_code': '11740', 'umd_name': '고덕동'},
                    {'apt_seq': '11740-1', 'apt_name': '고덕그라시움', 'region_code': '11740', 'umd_name': '고덕동'}]
    rows, stat = job.build(Db(), fetch=pages.__getitem__, sleep=lambda s: None)
    assert sorted(rows) == [('11740-1', '고덕그라시움', 'same'), ('11740-4214', '고덕래미안힐스테이트', 'order')]
    assert stat['no_code'] == 1 and stat['titles'] == 2


def test_job_stops_on_block():
    import pytest
    from jobs import aptwiki as job

    def fetch(url):
        raise job.Blocked('HTTP 429')
    with pytest.raises(job.Blocked):
        job.build(None, fetch=fetch, sleep=lambda s: None)
