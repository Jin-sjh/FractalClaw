"""环境错误（操作系统层面的失败，如 0xC0000142）：验收、修复、评测与门槛（I-010）。"""

import sys

import pytest

from experiments.harness import gates, taskset
from experiments.harness.metrics import summarize_groups
from experiments.harness.runner import TaskRunResult
from fractalclaw.orchestration import orchestrator as orch_mod
from fractalclaw.orchestration.protocol import CommandCheck
from fractalclaw.orchestration.verify import CheckResult, VerificationResult, verify
from tests.v2_helpers import (
    RoutedProvider,
    context,
    make_orchestrator,
    make_root,
    plan_text,
    subtask,
    writes,
)

ENV_CODE = 3221225794  # 0xC0000142, as Windows reports it (unsigned)
ENV_EXIT_ARG = ENV_CODE - (1 << 32)  # os._exit takes a signed C int


# ---- 验收：命令以环境错误结束


@pytest.mark.skipif(sys.platform != "win32", reason="0xC0000142 是 Windows 的退出码")
async def test_verify_flags_environment_exit(tmp_path):
    check = CommandCheck(kind="command", command=f'python -c "import os; os._exit({ENV_EXIT_ARG})"')
    result = await verify([check], tmp_path)
    assert result.passed is False
    assert result.environment_error is True
    assert "环境错误" in result.results[0].detail


async def test_verify_ordinary_failure_is_not_environment(tmp_path):
    check = CommandCheck(kind="command", command='python -c "import sys; sys.exit(3)"')
    result = await verify([check], tmp_path)
    assert result.environment_error is False


# ---- 评测：官方评分器


def test_scorer_flags_environment_exit(monkeypatch, tmp_path):
    monkeypatch.setattr(taskset, "_run_command", lambda argv, workdir, timeout: (ENV_CODE, ""))
    check = taskset._parse_check({"command": "python -c 'pass'"}, "t", 0)
    ev = taskset._evaluate_check(check, tmp_path)
    assert ev["environment"] is True and ev["passed"] is False
    result = taskset.EvaluationResult(passed=False, checks=[ev])
    assert result.environment_error is True


def test_scorer_ordinary_failure_is_not_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(taskset, "_run_command", lambda argv, workdir, timeout: (1, ""))
    check = taskset._parse_check({"command": "python -c 'pass'"}, "t", 0)
    ev = taskset._evaluate_check(check, tmp_path)
    assert ev["passed"] is False and not ev.get("environment")


# ---- 修复：环境错误时不重试、不升级、不接手


async def test_environment_failure_stops_repair_ladder(tmp_path, monkeypatch):
    env_result = VerificationResult(
        results=[CheckResult("运行 python -c ...", False, "环境错误", environment=True)]
    )

    async def fake_verify(checks, workdir):
        return env_result

    monkeypatch.setattr(orch_mod, "verify", fake_verify)
    strong = RoutedProvider({}, default=[plan_text(subtask("a", ["a.py"]), contract="C")])
    small = RoutedProvider({}, default=writes("a.py", "x = 1"))
    agent = make_root(strong, tmp_path / "ws")
    orch = make_orchestrator(agent, small)
    await orch.run(context())
    attempts = orch.outcomes["a"].attempts
    assert len(attempts) == 1
    assert attempts[0].verification.environment_error is True


# ---- 指标与门槛


def _result(group, success=True, env=False, cost=0.1):
    return TaskRunResult(group=group, task_id="t", run_id=None, success=success,
                         agent_success=None, run_status="completed", cost=cost,
                         environment_error=env)


def test_metrics_count_environment_errors():
    results = [_result("A"), _result("A", success=False, env=True), _result("C2")]
    summary = summarize_groups(results)
    assert summary["A"]["environment_errors"] == 1
    assert summary["C2"]["environment_errors"] == 0


def _row(tasks, successes, env=0, median=1.0):
    return {"tasks": tasks, "successes": successes, "success_rate": successes / tasks,
            "median_cost_per_success": median, "environment_errors": env,
            "v2_generic_rate": 0.0, "v2_plan_failure_rate": 0.0}


def test_gate_refuses_group_with_environment_errors():
    s = {"A": _row(20, 16), "C2": _row(20, 16, env=1)}
    assert gates.check_cp3_success(s).verdict == gates.INSUFFICIENT
    assert gates.check_cp3_cost(s).verdict == gates.INSUFFICIENT
    assert "环境错误" in gates.check_cp3_success(s).detail
    cp2 = gates.check_cp2_rate(s, "C2", "v2_generic_rate", 0.25, "g")
    assert cp2.verdict == gates.INSUFFICIENT


def test_gate_unaffected_without_environment_errors():
    s = {"A": _row(20, 16), "C2": _row(20, 16)}
    assert gates.check_cp3_success(s).verdict == gates.PASS


def test_v2_verification_event_marks_run_environment_invalid(tmp_path):
    import json

    from experiments.harness.runner import _environment_in_events

    events = tmp_path / "events.jsonl"
    rows = [
        {"event_type": "task_verified", "metadata": {"environment_error": False}},
        {"event_type": "task_verified", "metadata": {"environment_error": True}},
    ]
    events.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    assert _environment_in_events(events) is True
    clean = tmp_path / "clean.jsonl"
    clean.write_text(json.dumps(rows[0]), encoding="utf-8")
    assert _environment_in_events(clean) is False
    assert _environment_in_events(tmp_path / "absent.jsonl") is False
