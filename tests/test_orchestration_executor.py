"""执行者的构造、运行与禁止派生（agent-type-catalog、agent-loop 规格）。"""

from pathlib import Path

import pytest

from fractalclaw.agent.base import (
    AgentConfig,
    AgentContext,
    ProtocolViolationError,
    SubAgentRequirement,
)
from fractalclaw.agent.factory import AgentFactory
from fractalclaw.common.run_context import RunContext
from fractalclaw.llm import LLMConfig
from fractalclaw.memory.models import MemoryConfig
from fractalclaw.monitor.events import EventCollector, EventType, set_event_collector
from fractalclaw.orchestration.catalog import load_catalog
from fractalclaw.orchestration.providers import ResolvedModel
from tests.fakes import ScriptedProvider, text, tool_call

REPO_CONFIGS = Path(__file__).parent.parent / "configs"
BRIEF = "BRIEF-TEXT-UNIQUE-77"


@pytest.fixture
def collector(tmp_path):
    c = EventCollector(tmp_path)
    c.set_task("t1")
    set_event_collector(c)
    yield c
    set_event_collector(None)


def root_config(max_tokens=4096):
    return AgentConfig(
        name="Root",
        llm_config=LLMConfig(model="strong-x", stream=False, max_retries=0, max_tokens=max_tokens),
        memory_config=MemoryConfig(
            enable_persistence=False, enable_session_save=False, enable_daily_log=False
        ),
    )


def make_executor(
    script, tmp_path, type_id="research", tier="small", factory=None, max_tokens=4096
):
    provider = ScriptedProvider(script)
    model = ResolvedModel(
        model_id="small-y", api_model="small-y", provider=provider, provider_name="x"
    )
    factory = factory or AgentFactory(config_dir=REPO_CONFIGS)
    agent_type = load_catalog(REPO_CONFIGS / "agent_types").get(type_id)
    workspace = tmp_path / "ws"
    workspace.mkdir(exist_ok=True)
    executor = factory.create_executor(
        agent_type, model, workspace, root_config=root_config(max_tokens), tier=tier
    )
    return executor, provider


async def run(executor, run_id="t1"):
    return await executor.run_as_executor(
        AgentContext(task=BRIEF, metadata={"run_context": RunContext(run_id=run_id)})
    )


def tool_names(tools):
    return sorted(t["function"]["name"] for t in tools)


class TestCreateExecutor:
    async def test_tools_are_exactly_the_type_tools(self, tmp_path):
        executor, provider = make_executor([text("done")], tmp_path, type_id="research")
        await run(executor)
        expected = sorted(["read", "write", "search", "find_files"])
        assert tool_names(provider.tools_seen[0]) == expected

    def test_config(self, tmp_path):
        executor, provider = make_executor([], tmp_path, type_id="code_write", tier="small")
        cfg = executor.config
        assert cfg.harness_role == "executor" and cfg.harness_tier == "small"
        assert cfg.iteration_limit_is_failure is True
        assert cfg.max_iterations == 20
        assert cfg.plan_config.max_depth == 0
        assert cfg.llm_config.model == "small-y"
        assert cfg.llm_config.response_format is None
        assert executor.workspace_path == tmp_path / "ws"
        assert provider.call_count == 0

    def test_executor_gets_room_for_long_files_and_thinking(self, tmp_path):
        # C2 试跑：执行者继承根节点的 4096，写大文件的调用被截断，文件始终没生成（semver）
        executor, _ = make_executor([], tmp_path, type_id="code_write")
        assert executor.config.llm_config.max_tokens >= 16384

    def test_executor_keeps_a_larger_root_limit(self, tmp_path):
        executor, _ = make_executor([], tmp_path, max_tokens=32768)
        assert executor.config.llm_config.max_tokens == 32768

    def test_no_config_generation(self, tmp_path, monkeypatch):
        factory = AgentFactory(config_dir=REPO_CONFIGS)

        async def boom(*a, **k):
            raise AssertionError("config generation must not run")

        monkeypatch.setattr(factory, "create_runtime_child", boom)
        _, provider = make_executor([], tmp_path, factory=factory)
        assert provider.call_count == 0


class TestRunAsExecutor:
    async def test_single_step_no_evaluation_or_reflection(self, tmp_path):
        # 脚本只有执行所需的回复：多出一次评估或反思调用就会用完脚本而失败
        executor, provider = make_executor(
            [
                tool_call("write", {"file_path": "out.json", "content": "{}"}),
                text("wrote out.json"),
            ],
            tmp_path,
        )
        result = await run(executor)
        assert result.success
        assert provider.call_count == 2
        assert (tmp_path / "ws" / "out.json").exists()
        first_user = [m for m in provider.calls[0] if m.role.value == "user"]
        assert len(first_user) == 1 and BRIEF in first_user[0].content
        assert result.metadata["run_status"] == "completed"

    async def test_system_prompt_is_type_template(self, tmp_path):
        executor, provider = make_executor([text("done")], tmp_path, type_id="code_write")
        await run(executor)
        system = [m for m in provider.calls[0] if m.role.value == "system"]
        assert system and "代码执行者" in system[0].content

    async def test_iteration_limit_is_failure(self, tmp_path):
        script = [tool_call("find_files", {"pattern": f"*{i}*"}) for i in range(25)]
        executor, provider = make_executor(script, tmp_path)
        result = await run(executor)
        assert provider.call_count == 20
        assert result.success is False

    async def test_llm_calls_labeled(self, tmp_path, collector):
        executor, _ = make_executor([text("done")], tmp_path, tier="small")
        await run(executor)
        collector.stop()
        calls = [e for e in collector.read_events("t1") if e.event_type is EventType.LLM_CALL]
        assert calls and calls[0].metadata["harness_role"] == "executor"
        assert calls[0].metadata["harness_tier"] == "small"
        events = collector.read_events("t1")
        finished = [e for e in events if e.event_type is EventType.NODE_FINISHED]
        assert len(finished) == 1

    async def test_no_children_after_run(self, tmp_path):
        executor, _ = make_executor([text("done")], tmp_path)
        await run(executor)
        assert executor.get_children() == []


class TestNoSpawning:
    async def test_create_subagent_rejected(self, tmp_path, collector):
        executor, _ = make_executor([], tmp_path)
        requirement = SubAgentRequirement(
            agent_name="child", agent_type="worker", task_description="x", expected_output="y"
        )
        with pytest.raises(ProtocolViolationError):
            await executor._create_subagent(requirement, depth=1)
        assert executor.get_children() == []
        collector.stop()
        violations = [
            e for e in collector.read_events("t1") if e.event_type is EventType.PROTOCOL_VIOLATION
        ]
        assert len(violations) == 1
        assert violations[0].agent_id == executor.id


class TestExecutorAuthorization:
    def test_authorization_from_type_and_resolved_workspace(self, tmp_path):
        executor, _ = make_executor([], tmp_path, type_id="code_write")
        auth = executor.tools.authorization
        resolved = str((tmp_path / "ws").resolve())
        assert auth.readable == (resolved,) and auth.writable == (resolved,)
        assert auth.command_level == "restricted"
        assert auth.command_allowlist == ("python",)
        assert auth.mode == "enforce"

    def test_research_is_closed(self, tmp_path):
        executor, _ = make_executor([], tmp_path, type_id="research")
        assert executor.tools.authorization.command_level == "closed"

    def test_mode_follows_settings(self, tmp_path):
        config_dir = tmp_path / "cfg"
        config_dir.mkdir()
        text = "governance:\n  mode: enforce\n"
        (config_dir / "settings.yaml").write_text(text, encoding="utf-8")
        factory = AgentFactory(config_dir=config_dir)
        executor, _ = make_executor([], tmp_path, type_id="research", factory=factory)
        assert executor.tools.authorization.mode == "enforce"

    def test_non_executor_agents_have_no_authorization(self):
        agent = AgentFactory(config_dir=REPO_CONFIGS).create_from_config(
            AgentConfig(name="Root", llm_config=LLMConfig(model="m", stream=False))
        )
        assert agent.tools.authorization is None

    def test_scrub_flag_follows_settings(self, tmp_path):
        config_dir = tmp_path / "cfg"
        config_dir.mkdir()
        (config_dir / "settings.yaml").write_text(
            "security:\n  scrub_subprocess_env: true\n", encoding="utf-8"
        )
        factory = AgentFactory(config_dir=config_dir)
        executor, _ = make_executor([], tmp_path, type_id="research", factory=factory)
        assert executor.tools.scrub_env is True


class TestDefaultIsEnforce:
    async def test_default_config_denies_outside_write(self, tmp_path):
        executor, _ = make_executor([], tmp_path, type_id="research")
        outside = tmp_path / "escaped.txt"
        call = await executor.tools.execute("write", {"file_path": str(outside), "content": "x"})
        assert call.status.value == "failed"
        assert not outside.exists()
