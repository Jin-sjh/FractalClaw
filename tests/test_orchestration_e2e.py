"""根节点分流到 v2 路径（agent-loop 规格“v2 路径入口”）。"""

import subprocess
import sys

import pytest

from fractalclaw.agent.harness_config import HarnessConfig
from fractalclaw.common.run_context import BudgetLimits, RunContext
from fractalclaw.monitor.events import EventCollector, EventType, set_event_collector
from fractalclaw.orchestration import orchestrator as orchestrator_module
from tests.fakes import text
from tests.v2_helpers import (
    SMALL,
    STRONG,
    RoutedProvider,
    context,
    make_root,
    plan_text,
    subtask,
    writes,
)

V2_TYPES = {
    EventType.PLAN_VALIDATED,
    EventType.TASK_VERIFIED,
    EventType.REPAIR_ESCALATED,
    EventType.GENERIC_EXECUTOR_USED,
    EventType.PROTOCOL_VIOLATION,
}


@pytest.fixture
def collector(tmp_path):
    c = EventCollector(tmp_path)
    c.set_task("t1")
    set_event_collector(c)
    yield c
    set_event_collector(None)


@pytest.fixture
def small_resolver(monkeypatch):
    """让根节点内部创建的解析器把小模型解析到给定的脚本化提供方，不读 models.yaml 和环境变量。"""
    holder = {}
    real_init = orchestrator_module.V2Orchestrator.__init__

    def init(self, agent, **kwargs):
        from fractalclaw.llm.model_profile import ModelRegistry
        from fractalclaw.orchestration.providers import ProviderResolver

        resolver = ProviderResolver(ModelRegistry())
        resolver.register(SMALL, holder["small"])
        kwargs.setdefault("resolver", resolver)
        real_init(self, agent, **kwargs)

    monkeypatch.setattr(orchestrator_module.V2Orchestrator, "__init__", init)
    return holder


class TestRootRouting:
    async def test_v2_root_runs_orchestrator_with_two_providers(
        self, tmp_path, collector, small_resolver
    ):
        strong = RoutedProvider(
            {"GOAL-B": writes("b.py", "ok-b")},
            default=[plan_text(
                subtask("a", ["a.py"], type_="code_write"),
                subtask("b", ["b.py"], type_="generic"),
            )],
        )
        small = RoutedProvider({"GOAL-A": writes("a.py", "ok-a")})
        small_resolver["small"] = small
        agent = make_root(strong, tmp_path / "ws")

        result = await agent.run(context())

        assert result.success, result.error
        assert result.metadata["execution_mode"] == "v2"
        assert result.metadata["run_status"] == "completed"
        assert strong.call_count == 3  # 规划 + generic 执行者两次
        assert small.call_count == 2
        collector.stop()
        events = collector.read_events("t1")
        calls = [e for e in events if e.event_type is EventType.LLM_CALL]
        by_role = {
            (e.metadata.get("harness_role"), e.metadata.get("harness_tier"), e.metadata["model"])
            for e in calls
        }
        assert by_role == {
            ("planner", "strong", STRONG),
            ("executor", "strong", STRONG),
            ("executor", "small", SMALL),
        }
        generic = [e for e in events if e.event_type is EventType.GENERIC_EXECUTOR_USED]
        assert len(generic) == 1
        finished = [e for e in events if e.event_type is EventType.NODE_FINISHED]
        assert finished[-1].agent_id == agent.id

    async def test_budget_exceeded_ends_run_as_budget_exceeded(self, tmp_path, small_resolver):
        strong = RoutedProvider(
            {"GOAL-A": [text("no")] * 5}, default=[plan_text(subtask("a", ["a.py"]))]
        )
        small = RoutedProvider({"GOAL-A": [text("no")] * 5})
        small_resolver["small"] = small
        agent = make_root(strong, tmp_path / "ws")
        run_context = RunContext(
            run_id="t1", limits=BudgetLimits(max_cost=0.0002),
            prices={STRONG: (0.01, 0.01), SMALL: (0.01, 0.01)},
        )
        result = await agent.run(context(run_context=run_context))
        assert result.success is False
        assert result.metadata["run_status"] == "budget_exceeded"


class TestLegacyUnchanged:
    def _legacy_script(self):
        # 根节点的 legacy 路径：阶段 1 判定不委派 → 自己执行的步骤 → 回答
        return [
            text('{"needs_delegation": false, "reasoning": "simple"}'),
            text('{"complexity": "simple", "steps": ["answer"]}'),
            text("legacy answer"),
        ]

    async def _run(self, tmp_path, name, harness, collector):
        provider = RoutedProvider(default=self._legacy_script())
        agent = make_root(provider, tmp_path / name, harness=harness)
        result = await agent.run(context())
        events = [e.event_type for e in collector.read_events("t1") if e.agent_id == agent.id]
        return result, provider, events

    async def test_legacy_matches_unset_and_never_touches_v2(
        self, tmp_path, collector, monkeypatch
    ):
        async def boom(*a, **k):
            raise AssertionError("v2 orchestrator must not run")

        monkeypatch.setattr(orchestrator_module.V2Orchestrator, "run", boom)
        unset_result, unset_provider, unset_events = await self._run(
            tmp_path, "unset", HarnessConfig(), collector
        )
        legacy_result, legacy_provider, legacy_events = await self._run(
            tmp_path, "legacy", HarnessConfig(protocol="legacy"), collector
        )
        assert unset_result.output == legacy_result.output
        assert [len(c) for c in unset_provider.calls] == [len(c) for c in legacy_provider.calls]
        assert [c.response_format for c in legacy_provider.configs_seen] == [None] * len(
            legacy_provider.configs_seen
        )
        assert unset_events == legacy_events
        assert not V2_TYPES & set(legacy_events)


class TestChildNotRouted:
    async def test_child_node_with_v2_config_uses_legacy(self, tmp_path, monkeypatch):
        async def boom(*a, **k):
            raise AssertionError("v2 orchestrator must not run for child nodes")

        monkeypatch.setattr(orchestrator_module.V2Orchestrator, "run", boom)
        provider = RoutedProvider(default=[
            text('{"complexity": "simple", "steps": ["answer"]}'),
            text("child answer"),
        ] + [text("ok")] * 5)
        agent = make_root(provider, tmp_path / "ws")
        child_context = context()
        child_context.parent_id = "parent-1"
        child_context.depth = 1
        result = await agent.run(child_context)
        assert "v2" != result.metadata.get("execution_mode")


class TestBothPathsOnSameTask:
    """同一个任务分别以 legacy 和 v2 用脚本化模型端到端运行。"""

    TASK = "create a.py that contains the text ok-a"

    async def _run_legacy(self, tmp_path, collector):
        from fractalclaw.tools.builtin import WriteTool
        from tests.fakes import tool_call

        provider = RoutedProvider(default=[
            text('{"needs_delegation": false, "reasoning": "simple"}'),
            text('{"complexity": "simple", "steps": ["write a.py"]}'),
            tool_call("write", {"file_path": "a.py", "content": "# ok-a"}),
            text("wrote a.py"),
            *[text("ok")] * 3,  # legacy 在执行后还会请求评估
        ])
        agent = make_root(
            provider, tmp_path / "legacy", harness=HarnessConfig(), tools=[WriteTool()]
        )
        result = await agent.run(context(task=self.TASK))
        return agent, result

    async def _run_v2(self, tmp_path, small_resolver):
        strong = RoutedProvider(default=[plan_text(subtask("a", ["a.py"], goal="GOAL-A"))])
        small = RoutedProvider({"GOAL-A": writes("a.py", "# ok-a")})
        small_resolver["small"] = small
        agent = make_root(strong, tmp_path / "v2")
        result = await agent.run(context(task=self.TASK))
        return agent, result

    async def test_legacy_and_v2_both_complete(self, tmp_path, collector, small_resolver):
        legacy_agent, legacy = await self._run_legacy(tmp_path, collector)
        v2_agent, v2 = await self._run_v2(tmp_path, small_resolver)

        assert legacy.success, legacy.error
        assert v2.success, v2.error
        assert (tmp_path / "legacy" / "a.py").read_text(encoding="utf-8") == "# ok-a"
        assert (tmp_path / "v2" / "a.py").read_text(encoding="utf-8") == "# ok-a"
        assert v2.metadata["execution_mode"] == "v2"
        assert legacy.metadata.get("execution_mode") != "v2"

        collector.stop()
        events = collector.read_events("t1")
        legacy_types = {e.event_type for e in events if e.agent_id == legacy_agent.id}
        v2_types = {e.event_type for e in events if e.event_type in V2_TYPES}
        assert not V2_TYPES & legacy_types
        assert EventType.PLAN_VALIDATED in v2_types and EventType.TASK_VERIFIED in v2_types


def test_importing_agent_base_does_not_import_orchestration():
    code = (
        "import sys, fractalclaw.agent.base; "
        "sys.exit(1 if any(m.startswith('fractalclaw.orchestration') for m in sys.modules) else 0)"
    )
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
