from backend.app.course_mentions import bare_list, catalog_list, rank_mention


def test_ordinal_abbreviations_and_catalog_boundaries():
    catalog = {"A":{"name":"高等数学（一）"}, "B":{"name":"高等数学（二）"},
               "C":{"name":"高等代数（一）"}, "D":{"name":"大学物理（上）"},
               "E":{"name":"线性代数"}, "F":{"name":"商务英语写作"}}
    for term, code in [("高数1","A"),("高等数学Ⅱ","B"),("大学物理１","D"),("线代","E")]:
        assert rank_mention(term,catalog)["code"] == code
    for term in ("商务英语2","高等数学","高数3","不存在的课程"):
        assert not rank_mention(term,catalog)["code"]
    assert not rank_mention("线代",dict(catalog,G={"name":"线性代数"}))["code"]
    for msg in ("大学物理1、线代", "高数Ⅰ，线代，我是商学院的学生"):
        assert bare_list(msg,catalog_list(msg,catalog))
    for msg in ("大学物理1、线代，哪门更适合我？","高数Ⅰ，线代，帮我比较","线代怎么样"):
        assert not bare_list(msg,catalog_list(msg,catalog))
