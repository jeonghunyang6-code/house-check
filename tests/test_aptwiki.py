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
