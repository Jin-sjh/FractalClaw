"""legacy 运行时的暂存：生成后暂存、工具只能是内置、按名称选用（agent-staging 规格）。

每个用例都使用 tmp_path 下的配置副本，不写真实的 configs/staged_agents。
"""

import shutil
from pathlib import Path

import pytest
import yaml

from fractalclaw.agent.base import AgentConfig, AgentRole, SubAgentRequirement
from fractalclaw.agent.factory import AgentFactory
from fractalclaw.llm import LLMConfig
from fractalclaw.scheduler.agent_workspace import AgentWorkspaceManager
from fractalclaw.staging.runtime import StagingError, check_builtin_tools, payload_from_config
from fractalclaw.staging.store import StagingStore

REAL_CONFIGS = Path(__file__).parent.parent / "configs"


class DummyProvider:
    async def complete(self, messages, config, tools=None):
        raise NotImplementedError

    async def stream(self, messages, config, tools=None):
        if False:
            yield ""


def make_configs(tmp_path: Path, enabled: bool) -> Path:
    target = tmp_path / "configs"
    shutil.copytree(REAL_CONFIGS, target, ignore=shutil.ignore_patterns("agents", "staged_agents"))
    settings = target / "settings.yaml"
    data = yaml.safe_load(settings.read_text(encoding="utf-8")) or {}
    data["staging"] = {"enabled": enabled}
    settings.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return target


async def make_parent(factory, workspace_manager):
    parent = factory.create_from_config(
        AgentConfig(
            name="Root",
            description="Coordinate the task",
            role=AgentRole.ROOT,
            llm_config=LLMConfig(model="gpt-4-turbo", stream=False),
            enable_planning=True,
        )
    )
    workspace = await workspace_manager.create_agent_workspace(parent)
    parent.set_workspace(workspace, workspace_manager)
    return parent


def requirement(name="LogSummarizer", tools=("read",), stored=None):
    return SubAgentRequirement(
        agent_name=name,
        agent_type="research",
        task_description="整理日志文件并统计错误数量",
        required_tools=list(tools),
        expected_output="A summary",
        stored_agent=stored,
    )


def build(tmp_path, enabled):
    import asyncio

    config_dir = make_configs(tmp_path, enabled)
    workspace_manager = AgentWorkspaceManager(tmp_path / "ws")
    factory = AgentFactory(
        config_dir=config_dir, llm_provider=DummyProvider(), workspace_manager=workspace_manager
    )
    return config_dir, factory, workspace_manager, asyncio


def test_disabled_writes_nothing_and_keeps_generated_source(tmp_path):
    config_dir, factory, wm, asyncio = build(tmp_path, enabled=False)

    async def _run():
        parent = await make_parent(factory, wm)
        artifacts = await factory.create_runtime_child(parent, requirement(), depth=1)
        assert artifacts.source == "generated"
        assert artifacts.staged_id is None
        assert not (config_dir / "staged_agents").exists()

    asyncio.run(_run())


def test_enabled_stages_generated_agent(tmp_path):
    config_dir, factory, wm, asyncio = build(tmp_path, enabled=True)

    async def _run():
        parent = await make_parent(factory, wm)
        artifacts = await factory.create_runtime_child(parent, requirement(), depth=1)
        assert artifacts.source == "staged"
        assert artifacts.staged_id
        assert len(artifacts.type_hash) == 12
        store = StagingStore(config_dir / "staged_agents")
        entry = store.get(artifacts.staged_id)
        assert entry.description.startswith("整理日志文件")
        assert store.config_path(entry.id).exists()

    asyncio.run(_run())


def test_staged_payload_has_no_lineage(tmp_path):
    config_dir, factory, wm, asyncio = build(tmp_path, enabled=True)

    async def _run():
        parent = await make_parent(factory, wm)
        artifacts = await factory.create_runtime_child(parent, requirement(), depth=1)
        stored = StagingStore(config_dir / "staged_agents").read_config(artifacts.staged_id)
        assert set(stored) <= {"role", "description", "llm", "behavior", "system_prompt", "tools"}
        assert "metadata" not in stored and "parent_agent" not in str(stored)

    asyncio.run(_run())


def test_non_builtin_tool_is_rejected_with_name(tmp_path):
    config_dir, factory, wm, asyncio = build(tmp_path, enabled=True)

    async def _run():
        parent = await make_parent(factory, wm)
        with pytest.raises(StagingError, match="not_a_real_tool"):
            await factory.create_runtime_child(
                parent, requirement(tools=("not_a_real_tool",)), depth=1
            )
        assert not list((config_dir / "staged_agents").glob("*.yaml"))

    asyncio.run(_run())


def test_check_builtin_tools_names_the_bad_one():
    with pytest.raises(StagingError, match="bogus"):
        check_builtin_tools(["read", "bogus"], {"read", "write"})
    check_builtin_tools(["read"], {"read"})


def test_select_staged_agent_uses_stored_prompt_and_counts_call(tmp_path):
    config_dir, factory, wm, asyncio = build(tmp_path, enabled=True)

    async def _run():
        parent = await make_parent(factory, wm)
        first = await factory.create_runtime_child(parent, requirement(), depth=1)
        store = StagingStore(config_dir / "staged_agents")
        stored_prompt = store.read_config(first.staged_id)["system_prompt"]

        second = await factory.create_runtime_child(
            parent, requirement(name="Other", stored=first.staged_id), depth=1
        )
        assert second.source == "staged"
        assert second.config["system_prompt"] == stored_prompt
        assert store.get(first.staged_id).call_count == 1

    asyncio.run(_run())


def test_select_catalog_type_uses_type_prompt(tmp_path):
    config_dir, factory, wm, asyncio = build(tmp_path, enabled=True)

    async def _run():
        parent = await make_parent(factory, wm)
        artifacts = await factory.create_runtime_child(
            parent, requirement(name="Coder", stored="research"), depth=1
        )
        assert artifacts.source == "builtin"
        import hashlib

        digest = hashlib.sha256((config_dir / "agent_types" / "research.yaml").read_bytes())
        assert artifacts.type_hash == digest.hexdigest()[:12]
        assert artifacts.config["system_prompt"]

    asyncio.run(_run())


def test_select_unknown_name_is_rejected(tmp_path):
    config_dir, factory, wm, asyncio = build(tmp_path, enabled=True)

    async def _run():
        parent = await make_parent(factory, wm)
        with pytest.raises(StagingError, match="没有名称为"):
            await factory.create_runtime_child(parent, requirement(stored="nope-123"), depth=1)

    asyncio.run(_run())


def test_payload_from_config_keeps_only_reusable_keys():
    cfg = {"name": "x", "role": "worker", "system_prompt": "p", "tools": [], "metadata": {"a": 1}}
    assert payload_from_config(cfg) == {"role": "worker", "system_prompt": "p", "tools": []}


def test_agent_spawned_event_carries_source_and_hash(tmp_path):
    from fractalclaw.monitor.events import EventCollector, EventType, set_event_collector

    config_dir, factory, wm, asyncio = build(tmp_path, enabled=True)
    collector = EventCollector(tmp_path / "events")
    seen = []
    collector.add_callback(seen.append)
    set_event_collector(collector)
    try:

        async def _run():
            parent = await make_parent(factory, wm)
            return await parent._create_subagent(requirement(), depth=1)

        asyncio.run(_run())
    finally:
        set_event_collector(None)

    spawned = [e for e in seen if e.event_type == EventType.AGENT_SPAWNED]
    assert spawned, "没有 agent_spawned 事件"
    meta = spawned[-1].metadata
    assert meta["source"] == "staged"
    assert len(meta["type_hash"]) == 12


def test_similar_request_reuses_staged_agent_without_new_entry(tmp_path):
    config_dir, factory, wm, asyncio = build(tmp_path, enabled=True)

    async def _run():
        parent = await make_parent(factory, wm)
        first = await factory.create_runtime_child(parent, requirement(), depth=1)
        second = await factory.create_runtime_child(
            parent, requirement(name="Again"), depth=1
        )
        assert second.source == "staged"
        assert second.staged_id == first.staged_id
        assert len(StagingStore(config_dir / "staged_agents").entries()) == 1

    asyncio.run(_run())


def test_selecting_cleared_agent_is_a_staging_error(tmp_path):
    from fractalclaw.staging.store import STATUS_CLEARED

    config_dir, factory, wm, asyncio = build(tmp_path, enabled=True)

    async def _run():
        parent = await make_parent(factory, wm)
        first = await factory.create_runtime_child(parent, requirement(), depth=1)
        store = StagingStore(config_dir / "staged_agents")
        entry = store.get(first.staged_id)
        entry.status = STATUS_CLEARED
        store.update(entry)
        with pytest.raises(StagingError, match="已被清理"):
            await factory.create_runtime_child(
                parent, requirement(name="X", stored=first.staged_id), depth=1
            )

    asyncio.run(_run())
