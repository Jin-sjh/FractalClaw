"""复用匹配（agent-staging 规格）。"""

from fractalclaw.staging.match import best_match, similarity


def test_similar_descriptions_match():
    assert similarity("整理日志文件并统计错误", "整理日志并统计错误数量") >= 0.5


def test_dissimilar_do_not_match():
    assert best_match("整理日志文件", [("x", "翻译法律合同")]) is None


def test_best_of_several_is_returned():
    cands = [("weak", "整理文件"), ("strong", "整理日志文件并统计错误")]
    assert best_match("整理日志文件并统计错误", cands) == "strong"


def test_threshold_is_injectable():
    assert best_match("整理日志", [("a", "整理日志文件")], threshold=0.99) is None
