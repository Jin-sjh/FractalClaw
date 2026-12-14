"""v2 规划：JSON 请求、代码校验、重试一次后退回自己执行（planning-protocol 规格）。"""

import json
from pathlib import Path

import pytest

from fractalclaw.agent.base import AgentConfig, AgentContext, AgentRole, BaseAgent
from fractalclaw.agent.harness_config import HarnessConfig
from fractalclaw.common.run_context import RunContext
from fractalclaw.llm import LLMConfig
from fractalclaw.llm.engine import LLMEngine, MessageRole
from fractalclaw.llm.model_profile import ModelRegistry
from fractalclaw.memory.manager import MemoryManager
from fractalclaw.memory.models import MemoryConfig
from fractalclaw.monitor.events import (
    FALLBACK_PLAN_VALIDATION_FAILED,
    EventCollector,
    EventType,
    set_event_collector,
)
from fractalclaw.orchestration.catalog import load_catalog
from fractalclaw.orchestration.orchestrator import V2Orchestrator
from fractalclaw.orchestration.providers import ProviderResolver
from fractalclaw.tools.manager import ToolManager
from tests.fakes import ScriptedProvider, text

REPO_CONFIGS = Path(__file__).parent.parent / "configs"
TASK = "TASK-TEXT-PLANNING-31"


@pytest.fixture
def collector(tmp_path):
    c = EventCollector(tmp_path)
    c.set_task("t1")
    set_event_collector(c)
    yield c
    set_event_collector(None)


def make_root(script, workspace: Path, model="strong-x"):
    provider = ScriptedProvider(script)
    config = AgentConfig(
        name="Root",
        role=AgentRole.ROOT,
        llm_config=LLMConfig(model=model, stream=False, max_retries=0),
        memory_config=MemoryConfig(
            enable_persistence=False, enable_session_save=False, enable_daily_log=False
        ),
        harness_config=HarnessConfig(protocol="v2"),
        enable_reflection=False,
    )
    engine = LLMEngine(config.llm_config, provider=provider)
    memory = MemoryManager(config.memory_config)
    agent = BaseAgent(config, llm_engine=engine, memory_manager=memory, tool_manager=ToolManager())
    workspace.mkdir(parents=True, exist_ok=True)
    agent.set_workspace(workspace, None)
    return agent, provider


def orchestrator(agent):
    return V2Orchestrator(
        agent,
        catalog=load_catalog(REPO_CONFIGS / "agent_types"),
        resolver=ProviderResolver(ModelRegistry()),
    )


def context():
    return AgentContext(task=TASK, metadata={"run_context": RunContext(run_id="t1")})


def valid_plan():
    return json.dumps({
        "protocol_version": 1,
        "interface_contract": "solve(x) returns int",
        "subtasks": [{
            "id": "a", "type": "code_write", "goal": "write a.py", "depends_on": [],
            "outputs": ["a.py"],
            "checks": [{"kind": "matches", "path": "a.py", "pattern": "def solve"}],
        }],
    })


def cyclic_plan():
    sub = {"type": "code_write", "goal": "g", "outputs": ["x.py"],
           "checks": [{"kind": "matches", "path": "x.py", "pattern": "x"}]}
    return json.dumps({"protocol_version": 1, "interface_contract": "", "subtasks": [
        {**sub, "id": "a", "depends_on": ["b"], "outputs": ["a.py"]},
        {**sub, "id": "b", "depends_on": ["a"], "outputs": ["b.py"]},
    ]})


def contents(messages, role):
    return "\n".join(m.content or "" for m in messages if m.role == role)


class TestPlanningRequest:
    async def test_json_mode_and_prompt(self, tmp_path):
        agent, provider = make_root([text(valid_plan())], tmp_path / "ws")
        (tmp_path / "ws" / "seed_data.csv").write_text("x", encoding="utf-8")
        orch = orchestrator(agent)
        agent._attach_run_context(context())

        plan = await orch.request_plan(context())

        assert plan is not None and plan.subtasks[0].id == "a"
        assert provider.configs_seen[0].response_format == {"type": "json_object"}
        prompt = contents(provider.calls[0], MessageRole.SYSTEM) + contents(
            provider.calls[0], MessageRole.USER
        )
        assert "json" in prompt.lower()
        for word in ("interface_contract", "subtasks", "depends_on", "outputs", "checks"):
            assert word in prompt
        for type_id in ("code_write", "code_modify", "research", "generic"):
            assert type_id in prompt
        assert "seed_data.csv" in prompt
        assert TASK in prompt
        assert '"protocol_version": 1' in prompt  # 完整示例

    async def test_planner_gets_room_for_thinking_tokens(self, tmp_path):
        # 思考模式的模型（DeepSeek）把思考 token 计入输出上限：4096 时内容为空（5.4 真实调用所见）
        agent, provider = make_root([text(valid_plan())], tmp_path / "ws")
        agent._attach_run_context(context())
        await orchestrator(agent).request_plan(context())
        assert provider.configs_seen[0].max_tokens >= 16384
        assert agent.llm.config.max_tokens < 16384

    async def test_root_engine_has_no_response_format(self, tmp_path):
        agent, _ = make_root([text(valid_plan())], tmp_path / "ws")
        agent._attach_run_context(context())
        await orchestrator(agent).request_plan(context())
        assert agent.llm.config.response_format is None

    async def test_framework_dirs_not_listed(self, tmp_path):
        agent, provider = make_root([text(valid_plan())], tmp_path / "ws")
        (tmp_path / "ws" / ".monitor").mkdir()
        (tmp_path / "ws" / ".monitor" / "secret_events.jsonl").write_text("x", encoding="utf-8")
        agent._attach_run_context(context())
        await orchestrator(agent).request_plan(context())
        assert "secret_events" not in contents(provider.calls[0], MessageRole.USER)

    async def test_plan_validated_event_and_planner_label(self, tmp_path, collector):
        agent, _ = make_root([text(valid_plan())], tmp_path / "ws")
        agent._attach_run_context(context())
        await orchestrator(agent).request_plan(context())
        collector.stop()
        events = collector.read_events("t1")
        validated = [e for e in events if e.event_type is EventType.PLAN_VALIDATED]
        assert len(validated) == 1 and validated[0].success is True
        calls = [e for e in events if e.event_type is EventType.LLM_CALL]
        assert calls[0].metadata["harness_role"] == "planner"
        assert calls[0].metadata["harness_tier"] == "strong"
        assert calls[0].agent_id == agent.id


class TestRetry:
    async def test_retry_contains_reason_not_previous_reply(self, tmp_path):
        agent, provider = make_root([text(cyclic_plan()), text(valid_plan())], tmp_path / "ws")
        agent._attach_run_context(context())
        plan = await orchestrator(agent).request_plan(context())
        assert plan is not None
        second = provider.calls[1]
        assert "成环" in contents(second, MessageRole.USER)
        assert cyclic_plan() not in "\n".join(m.content or "" for m in second)
        assert not [m for m in second if m.role == MessageRole.ASSISTANT]
        assert provider.configs_seen[1].response_format == {"type": "json_object"}

    async def test_empty_content_counts_as_invalid(self, tmp_path):
        agent, provider = make_root([text(""), text(valid_plan())], tmp_path / "ws")
        agent._attach_run_context(context())
        assert await orchestrator(agent).request_plan(context()) is not None
        assert "为空" in contents(provider.calls[1], MessageRole.USER)


class TestFallback:
    async def test_two_invalid_plans_fall_back_to_self_execution(self, tmp_path, collector):
        script = [
            text("not json"),
            text(cyclic_plan()),
            text('{"complexity": "simple", "steps": ["do it"]}'),
            text("self-executed answer"),
        ]
        agent, provider = make_root(script, tmp_path / "ws")
        result = await orchestrator(agent).run(context())

        assert result.output == "self-executed answer"
        assert provider.call_count == 4
        # 自己执行的请求不带 JSON 模式
        assert provider.configs_seen[2].response_format is None
        assert provider.configs_seen[3].response_format is None
        assert result.metadata["v2_fallback"] == FALLBACK_PLAN_VALIDATION_FAILED
        collector.stop()
        events = collector.read_events("t1")
        validated = [e for e in events if e.event_type is EventType.PLAN_VALIDATED]
        assert [e.success for e in validated] == [False, False]
        fallbacks = [e for e in events if e.event_type is EventType.FALLBACK]
        assert [e.metadata["fallback"] for e in fallbacks] == [FALLBACK_PLAN_VALIDATION_FAILED]
        calls = [e for e in events if e.event_type is EventType.LLM_CALL]
        roles = {e.metadata.get("harness_role") for e in calls}
        assert "executor" not in roles
        assert agent.get_children() == []

    async def test_fallback_iteration_limit_is_failure(self, tmp_path):
        from tests.fakes import tool_call

        script = [text("x"), text("y"), text('{"complexity": "simple", "steps": ["s"]}')]
        script += [tool_call("nope", {"i": i}) for i in range(30)]
        agent, _ = make_root(script, tmp_path / "ws")
        agent.config.max_iterations = 2
        result = await orchestrator(agent).run(context())
        assert result.success is False
        assert agent.config.iteration_limit_is_failure is False  # 只在本次退回中打开


def test_prompt_example_is_a_valid_plan():
    from fractalclaw.orchestration.orchestrator import PLAN_EXAMPLE
    from fractalclaw.orchestration.protocol import parse_and_validate

    catalog = load_catalog(REPO_CONFIGS / "agent_types")
    result = parse_and_validate(json.dumps(PLAN_EXAMPLE), catalog.ids(), ["python", "pytest"])
    assert result.ok, result.errors


class TestPlannerGuidanceOnChecks:
    def test_prompt_steers_checks_toward_behavior_not_spelling(self):
        from fractalclaw.orchestration.orchestrator import PLANNER_PROMPT

        # 真实试跑中规划者写的 `class X\(` 把合法的 `class X:` 误判为未通过
        assert "不要用正则限定写法" in PLANNER_PROMPT
        assert "不要写括号" in PLANNER_PROMPT
