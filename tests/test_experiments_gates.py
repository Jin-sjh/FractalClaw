"""CP2 / CP3 门槛判断与每次成功成本的中位数（experiments/harness）。"""

import pytest

from experiments.harness.gates import (
    FAIL,
    INSUFFICIENT,
    PASS,
    SOFT_FLAG,
    check_cp2_rate,
    check_cp3_cost,
    check_cp3_success,
    evaluate_cp2,
    evaluate_cp3,
)
from experiments.harness.metrics import summarize_groups
from experiments.harness.runner import TaskRunResult


def _row(tasks, successes, median=1.0, **v2):
    row = {
        "tasks": tasks,
        "successes": successes,
        "success_rate": successes / tasks,
        "median_cost_per_success": median,
        "v2_generic_rate": None,
        "v2_plan_failure_rate": None,
    }
    row.update(v2)
    return row


def _summary(a, c):
    return {"A": a, "C2": c}


# ---- median cost per success


def _run(group, success, cost):
    return TaskRunResult(group=group, task_id="t", run_id=None, success=success,
                         agent_success=None, run_status=None, cost=cost)


def test_median_cost_per_success_uses_only_successes_and_is_robust():
    results = [
        _run("A", True, 1.0), _run("A", True, 1.2), _run("A", True, 100.0),
        _run("A", False, 50.0),  # 失败的运行不计入成功成本
    ]
    row = summarize_groups(results)["A"]
    assert row["median_cost_per_success"] == pytest.approx(1.2)
    assert row["cost_per_success"] == pytest.approx((1.0 + 1.2 + 100.0 + 50.0) / 3)


def test_median_is_none_without_success():
    row = summarize_groups([_run("A", False, 1.0)])["A"]
    assert row["median_cost_per_success"] is None


# ---- CP2


def test_cp2_generic_pass_at_limit_and_fail_above():
    at = _summary(_row(20, 10), _row(20, 10, v2_generic_rate=0.25))
    assert check_cp2_rate(at, "C2", "v2_generic_rate", 0.25, "g").verdict == PASS
    over = _summary(_row(20, 10), _row(20, 10, v2_generic_rate=0.30))
    assert check_cp2_rate(over, "C2", "v2_generic_rate", 0.25, "g").verdict == FAIL


def test_cp2_insufficient_below_twenty_runs():
    s = _summary(_row(20, 10), _row(19, 10, v2_generic_rate=0.0))
    assert check_cp2_rate(s, "C2", "v2_generic_rate", 0.25, "g").verdict == INSUFFICIENT


def test_cp2_plan_failure_gate_and_both_reported():
    s = _summary(_row(20, 10), _row(20, 10, v2_generic_rate=0.125, v2_plan_failure_rate=0.25))
    results = {r.name: r.verdict for r in evaluate_cp2(s)}
    assert results == {"CP2-generic": PASS, "CP2-plan-failure": PASS}


# ---- CP3 success (tolerance 10 pp, soft flag one run beyond at n=20)


@pytest.mark.parametrize(
    "a_succ,c_succ,expected",
    [
        (16, 14, PASS),        # 差 10 pp，在容差内
        (16, 13, SOFT_FLAG),   # 差 15 pp，超出 10 pp 不超过 1/20
        (16, 12, FAIL),        # 差 20 pp
        (15, 15, PASS),
    ],
)
def test_cp3_success_gate(a_succ, c_succ, expected):
    s = _summary(_row(20, a_succ), _row(20, c_succ))
    assert check_cp3_success(s).verdict == expected


def test_cp3_success_insufficient_below_twenty():
    s = _summary(_row(20, 16), _row(19, 19))
    assert check_cp3_success(s).verdict == INSUFFICIENT


def test_cp3_success_missing_group_is_insufficient():
    assert check_cp3_success({"A": _row(20, 16)}).verdict == INSUFFICIENT


# ---- CP3 cost (median; need at least 5 successes per group)


def test_cp3_cost_pass_fail_and_ratio_boundary():
    base = _row(20, 10, median=1.0)
    assert check_cp3_cost(_summary(base, _row(20, 10, median=0.6))).verdict == PASS
    assert check_cp3_cost(_summary(base, _row(20, 10, median=0.61))).verdict == FAIL


def test_cp3_cost_insufficient_under_five_successes():
    s = _summary(_row(20, 10, median=1.0), _row(20, 4, median=0.1))
    assert check_cp3_cost(s).verdict == INSUFFICIENT


def test_evaluate_cp3_returns_both_gates():
    names = [r.name for r in evaluate_cp3(_summary(_row(20, 16), _row(20, 16)))]
    assert names == ["CP3-success", "CP3-cost"]


# ---- 汇总中存在哪些组，才评估哪些门


def test_evaluate_present_skips_missing_groups():
    from experiments.harness.gates import evaluate_present, format_gates

    assert evaluate_present({"A": _row(20, 16)}) == []
    only_c2 = evaluate_present({"C2": _row(20, 16, v2_generic_rate=0.1, v2_plan_failure_rate=0.0)})
    assert [r.name for r in only_c2] == ["CP2-generic", "CP2-plan-failure"]
    full = evaluate_present(_summary(_row(20, 16, median=1.0), _row(20, 16, median=0.5)))
    assert [r.name for r in full] == ["CP2-generic", "CP2-plan-failure", "CP3-success", "CP3-cost"]
    assert "CP3-success" in format_gates(full)
    assert format_gates([]) == ""
