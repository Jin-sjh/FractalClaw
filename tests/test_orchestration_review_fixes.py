"""阶段 5 审查发现的问题的回归测试：执行者异常、兄弟任务取消、符号链接、路径与命令边界。"""

import asyncio
import os

import pytest

from fractalclaw.orchestration.orchestrator import STATUS_PASSED
from fractalclaw.orchestration.protocol import ExistsCheck, MatchesCheck, parse_and_validate
from fractalclaw.orchestration.verify import verify
from tests.v2_helpers import (
    RoutedProvider,
    context,
    make_orchestrator,
    make_root,
    plan_text,
    subtask,
    writes,
)


def validate(*subtasks):
    text = plan_text(*subtasks).content
    return parse_and_validate(text, {"code_write", "generic"}, ["python", "pytest"])


def symlink_or_skip(link, target):
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("当前环境不能创建符号链接")


class TestExecutorExceptions:
    async def test_executor_exception_goes_up_the_repair_ladder(self, tmp_path):
        strong = RoutedProvider(
            {"GOAL-A": writes("a.py", "ok-a")},
            default=[plan_text(subtask("a", ["a.py"], goal="GOAL-A"))],
        )
        small = RoutedProvider({"GOAL-A": [RuntimeError("模型服务 500")] * 20})
        agent = make_root(strong, tmp_path / "ws")
        orch = make_orchestrator(agent, small)

        result = await orch.run(context())

        assert result.success, result.error
        outcome = orch.outcomes["a"]
        assert outcome.status == STATUS_PASSED
        assert [a.level for a in outcome.attempts][-1] == "escalate"
        assert "模型服务 500" in (outcome.attempts[0].result.error or "")


class TestSiblingCancellation:
    async def test_failing_subtask_cancels_running_siblings(self, tmp_path):
        strong = RoutedProvider(
            default=[plan_text(subtask("a", ["a.py"]), subtask("b", ["b.py"]))]
        )
        agent = make_root(strong, tmp_path / "ws")
        orch = make_orchestrator(agent, RoutedProvider())
        orch.harness.max_parallel = 2
        finished = []

        async def fake(outcome, context):
            if outcome.subtask.id == "a":
                raise RuntimeError("boom")
            await asyncio.sleep(0.4)
            finished.append(outcome.subtask.id)

        orch._run_subtask = fake

        with pytest.raises(RuntimeError):
            await orch.run(context())
        await asyncio.sleep(0.6)
        assert finished == []


class TestSymlinks:
    async def test_verify_rejects_symlink_leaving_the_workspace(self, tmp_path):
        outside = tmp_path / "secret.txt"
        outside.write_text("TOP-SECRET", encoding="utf-8")
        root = tmp_path / "ws"
        root.mkdir()
        symlink_or_skip(root / "report.json", outside)

        result = await verify([ExistsCheck(path="report.json")], root)
        assert not result.passed
        result = await verify([MatchesCheck(path="report.json", pattern="TOP-SECRET")], root)
        assert not result.passed

    async def test_snapshot_does_not_follow_symlinks(self, tmp_path):
        outside = tmp_path / "secret.txt"
        outside.write_text("TOP-SECRET", encoding="utf-8")
        strong = RoutedProvider(default=[plan_text(subtask("a", ["a.py"]))])
        agent = make_root(strong, tmp_path / "ws")
        symlink_or_skip(tmp_path / "ws" / "link.txt", outside)
        orch = make_orchestrator(agent, RoutedProvider())
        orch._plan = parse_and_validate(
            plan_text(subtask("a", ["a.py"])).content, {"code_write"}, ["python"]
        ).plan

        target = orch._attempt_workspace("a", 1, "initial")

        assert not (target / "link.txt").exists()
        assert not (target / "link.txt").is_symlink()


class TestPlanBoundaries:
    @pytest.mark.parametrize(
        "path", [".monitor/x.json", ".harness/x", "memory/a.md", "agents/a.yaml", "CONTRACT.md"]
    )
    def test_outputs_in_framework_paths_are_rejected(self, path):
        assert not validate(subtask("a", [path])).ok

    @pytest.mark.parametrize(
        "command", ["./pytest -q", "sub/python x.py", "C:\\x\\python.exe a.py"]
    )
    def test_command_with_path_separator_is_rejected(self, command):
        checks = [{"kind": "command", "command": command}]
        assert not validate(subtask("a", ["a.py"], checks=checks)).ok

    def test_overlap_is_case_insensitive(self):
        result = validate(subtask("a", ["Stats.py"]), subtask("b", ["stats.py"]))
        assert not result.ok


class TestSpecScenarios:
    async def test_escalated_calls_are_labelled_strong(self, tmp_path):
        from fractalclaw.monitor.events import EventCollector, set_event_collector

        collector = EventCollector(tmp_path)
        collector.set_task("t1")
        set_event_collector(collector)
        try:
            strong = RoutedProvider(
                {"GOAL-A": writes("a.py", "ok-a")},
                default=[plan_text(subtask("a", ["a.py"], goal="GOAL-A"))],
            )
            small = RoutedProvider({"GOAL-A": [RuntimeError("down")] * 20})
            agent = make_root(strong, tmp_path / "ws")
            await make_orchestrator(agent, small).run(context())
        finally:
            set_event_collector(None)
        collector.stop()
        calls = [
            e for e in collector.read_events("t1")
            if e.event_type.value == "llm_call" and e.metadata.get("harness_role") == "executor"
        ]
        assert any(e.metadata.get("harness_tier") == "strong" for e in calls)

    async def test_unregistered_model_fails_the_run_without_default_provider(self, tmp_path):
        from fractalclaw.agent.harness_config import HarnessConfig

        harness = HarnessConfig(protocol="v2", models={"strong": None, "small": "no-such-model"})
        strong = RoutedProvider(default=[plan_text(subtask("a", ["a.py"], goal="GOAL-A"))])
        agent = make_root(strong, tmp_path / "ws", harness=harness)
        orch = make_orchestrator(agent, RoutedProvider())

        result = await orch.run(context())

        assert not result.success
        assert result.metadata["termination_reason"] == "v2_config_error"
        assert "v2 运行无法开始" in result.error
