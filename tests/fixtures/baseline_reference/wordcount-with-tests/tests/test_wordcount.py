from wordcount import count_words

def test_a():
    assert count_words('a a') == {'a': 2}

def test_b():
    assert count_words('') == {}

def test_c():
    assert count_words('A!') == {'a': 1}
