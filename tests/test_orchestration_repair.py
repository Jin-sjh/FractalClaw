"""v2 验收与三级修复：重试 → 升级 → 接手（task-verification 规格）。"""

import pytest

from fractalclaw.common.run_context import BudgetExceeded, BudgetLimits, RunContext
from fractalclaw.llm.engine import MessageRole
from fractalclaw.monitor.events import EventCollector, EventType, set_event_collector
from tests.fakes import text
from tests.v2_helpers import (
    SMALL,
    STRONG,
    RoutedProvider,
    context,
    make_orchestrator,
    make_root,
    plan_text,
    subtask,
    user_text,
    writes,
)

NO_FILE = [text("SMALL-REPLY-MARKER: done")]


@pytest.fixture
def collector(tmp_path):
    c = EventCollector(tmp_path)
    c.set_task("t1")
    set_event_collector(c)
    yield c
    set_event_collector(None)


def all_text(messages):
    return "\n".join(m.content or "" for m in messages)


def system_text(messages):
    return "\n".join(m.content or "" for m in messages if m.role == MessageRole.SYSTEM)


def calls_for(provider, marker):
    return [c for c in provider.calls if marker in user_text(c)]


async def run(strong_routes, small_routes, *subtasks, tmp_path, run_context=None):
    strong = RoutedProvider(strong_routes, default=[plan_text(*subtasks, contract="SHARED-API")])
    small = RoutedProvider(small_routes)
    agent = make_root(strong, tmp_path / "ws")
    orch = make_orchestrator(agent, small)
    result = await orch.run(context(run_context=run_context))
    return orch, result, strong, small


class TestVerification:
    async def test_claimed_success_without_output_fails(self, tmp_path):
        orch, result, _, _ = await run(
            {"GOAL-A": NO_FILE * 5},
            {"GOAL-A": NO_FILE * 5},
            subtask("a", ["a.py"]),
            tmp_path=tmp_path,
        )
        first = orch.outcomes["a"].attempts[0]
        assert first.report["executor_success"] is True
        assert first.passed is False
        assert orch.outcomes["a"].status == "failed"
        assert not result.success


class TestRetry:
    async def test_retry_carries_failed_checks(self, tmp_path):
        orch, result, _, small = await run(
            {},
            {"GOAL-A": NO_FILE + writes("a.py", "ok-a")},
            subtask("a", ["a.py"]),
            tmp_path=tmp_path,
        )
        assert result.success
        assert [a.level for a in orch.outcomes["a"].attempts] == ["initial", "retry"]
        retry_brief = user_text(calls_for(small, "GOAL-A")[-2])
        assert "上一次尝试未通过验收" in retry_brief
        assert "文件不存在：a.py" in retry_brief
        # 新对话：重试的请求里没有上一次的回复
        assert "SMALL-REPLY-MARKER" not in all_text(calls_for(small, "GOAL-A")[-2])


class TestEscalation:
    async def test_escalation_goes_to_strong_without_small_history(self, tmp_path):
        failing_small = [
            *writes("scratch.txt", "junk", final="SMALL-REPLY-MARKER"),
            *writes("scratch.txt", "junk", final="SMALL-REPLY-MARKER"),
        ]
        orch, result, strong, _ = await run(
            {"GOAL-A": writes("a.py", "ok-a")},
            {"GOAL-A": failing_small},
            subtask("a", ["a.py"]),
            tmp_path=tmp_path,
        )
        assert result.success
        attempts = orch.outcomes["a"].attempts
        assert [a.level for a in attempts] == ["initial", "retry", "escalate"]
        escalate = attempts[-1]
        assert escalate.tier == "strong" and escalate.model_id == STRONG
        assert attempts[0].model_id == SMALL
        first_escalate_call = calls_for(strong, "GOAL-A")[0]
        assert "SMALL-REPLY-MARKER" not in all_text(first_escalate_call)
        assert "上一次尝试未通过验收" not in all_text(first_escalate_call)
        assert (attempts[0].workspace / "scratch.txt").exists()
        assert not (escalate.workspace / "scratch.txt").exists()
        assert "代码执行者" in system_text(first_escalate_call)  # 同类型模板

    async def test_takeover_uses_generic_with_full_plan_and_failure(self, tmp_path):
        orch, result, strong, _ = await run(
            {"GOAL-A": [text("strong could not"), *writes("a.py", "ok-a")]},
            {"GOAL-A": NO_FILE * 2, "GOAL-B": writes("b.py", "ok-b")},
            subtask("a", ["a.py"]),
            subtask("b", ["b.py"]),
            tmp_path=tmp_path,
        )
        assert result.success
        attempts = orch.outcomes["a"].attempts
        assert [a.level for a in attempts] == ["initial", "retry", "escalate", "takeover"]
        takeover = attempts[-1]
        assert takeover.type_id == "generic" and takeover.tier == "strong"
        call = calls_for(strong, "GOAL-A")[-2]
        brief = user_text(call)
        assert "GOAL-B" in brief and "SHARED-API" in brief  # 完整计划
        assert "上一次尝试未通过验收" in brief and "文件不存在：a.py" in brief
        assert "通用执行者" in system_text(call)

    async def test_stops_at_first_pass(self, tmp_path, collector):
        orch, result, strong, _ = await run(
            {}, {"GOAL-A": writes("a.py", "ok-a")}, subtask("a", ["a.py"]), tmp_path=tmp_path
        )
        assert result.success
        assert len(orch.outcomes["a"].attempts) == 1
        assert strong.call_count == 1
        collector.stop()
        events = collector.read_events("t1")
        assert not [e for e in events if e.event_type is EventType.REPAIR_ESCALATED]

    async def test_strong_tier_subtask_skips_escalation(self, tmp_path):
        orch, result, _, _ = await run(
            {"GOAL-A": NO_FILE * 2 + writes("a.py", "ok-a")},
            {},
            subtask("a", ["a.py"], type_="generic"),
            tmp_path=tmp_path,
        )
        assert result.success
        assert [a.level for a in orch.outcomes["a"].attempts] == ["initial", "retry", "takeover"]
        assert all(a.tier == "strong" for a in orch.outcomes["a"].attempts)

    async def test_passed_sibling_not_rerun(self, tmp_path):
        orch, result, _, _ = await run(
            {"GOAL-B": NO_FILE * 5},
            {"GOAL-A": writes("a.py", "ok-a"), "GOAL-B": NO_FILE * 5},
            subtask("a", ["a.py"]),
            subtask("b", ["b.py"]),
            tmp_path=tmp_path,
        )
        assert not result.success
        assert len(orch.outcomes["a"].attempts) == 1
        assert len(orch.outcomes["b"].attempts) == 4
        assert "b" in result.error and "a" not in result.error.split("：")[-1].split(", ")


class TestEvents:
    async def test_events_per_attempt_and_escalation(self, tmp_path, collector):
        orch, _, _, _ = await run(
            {"GOAL-A": NO_FILE * 5},
            {"GOAL-A": NO_FILE * 5},
            subtask("a", ["a.py"]),
            tmp_path=tmp_path,
        )
        collector.stop()
        events = collector.read_events("t1")
        verified = [e for e in events if e.event_type is EventType.TASK_VERIFIED]
        assert len(verified) == len(orch.outcomes["a"].attempts) == 4
        levels = [e.metadata["level"] for e in verified]
        assert levels == ["initial", "retry", "escalate", "takeover"]
        assert all(e.success is False for e in verified)
        escalated = [e for e in events if e.event_type is EventType.REPAIR_ESCALATED]
        assert [e.metadata["to_level"] for e in escalated] == ["escalate", "takeover"]
        generic = [e for e in events if e.event_type is EventType.GENERIC_EXECUTOR_USED]
        assert len(generic) == 1


class TestBudget:
    async def test_budget_exceeded_during_repair_stops_new_attempts(self, tmp_path):
        # 每次调用 15 token、每千 token 0.01 美元：0.00015 美元一次；第 4 次调用（升级）后超限
        run_context = RunContext(
            run_id="t1",
            limits=BudgetLimits(max_cost=0.0005),
            prices={STRONG: (0.01, 0.01), SMALL: (0.01, 0.01)},
        )
        strong = RoutedProvider(
            {"GOAL-A": NO_FILE * 5}, default=[plan_text(subtask("a", ["a.py"]))]
        )
        small = RoutedProvider({"GOAL-A": NO_FILE * 5})
        orch = make_orchestrator(make_root(strong, tmp_path / "ws"), small)
        with pytest.raises(BudgetExceeded):
            await orch.run(context(run_context=run_context))
        assert [a.level for a in orch.outcomes["a"].attempts] == ["initial", "retry", "escalate"]
        assert strong.call_count + small.call_count == 4
