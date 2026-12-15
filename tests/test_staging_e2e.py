"""端到端：legacy 生成并暂存 → 三次可用标记 → 提交 → 批准转正 → v2 执行者使用该类型。

全部在 tmp_path 下的配置副本上进行，不改真实的 configs/。
"""

import asyncio
import shutil
from datetime import datetime
from pathlib import Path

import yaml

from fractalclaw.agent.base import AgentConfig, AgentRole, SubAgentRequirement
from fractalclaw.agent.factory import AgentFactory
from fractalclaw.llm import LLMConfig
from fractalclaw.memory.models import MemoryConfig
from fractalclaw.orchestration.catalog import load_catalog
from fractalclaw.orchestration.providers import ResolvedModel
from fractalclaw.scheduler.agent_workspace import AgentWorkspaceManager
from fractalclaw.staging.lifecycle import mark, submit
from fractalclaw.staging.review import approve, pending
from fractalclaw.staging.store import StagingStore
from tests.fakes import ScriptedProvider

REAL_CONFIGS = Path(__file__).parent.parent / "configs"


class _Provider:
    async def complete(self, messages, config, tools=None):
        raise NotImplementedError

    async def stream(self, messages, config, tools=None):
        if False:
            yield ""


def test_stage_mark_submit_approve_then_v2_uses_type(tmp_path):
    configs = tmp_path / "configs"
    shutil.copytree(REAL_CONFIGS, configs, ignore=shutil.ignore_patterns("agents", "staged_agents"))
    settings = configs / "settings.yaml"
    data = yaml.safe_load(settings.read_text(encoding="utf-8")) or {}
    data["staging"] = {"enabled": True}
    settings.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")

    async def _legacy_stage():
        wm = AgentWorkspaceManager(tmp_path / "ws")
        factory = AgentFactory(config_dir=configs, llm_provider=_Provider(), workspace_manager=wm)
        parent = factory.create_from_config(
            AgentConfig(
                name="Root",
                description="Coordinate",
                role=AgentRole.ROOT,
                llm_config=LLMConfig(model="gpt-4-turbo", stream=False),
                enable_planning=True,
            )
        )
        ws = await wm.create_agent_workspace(parent)
        parent.set_workspace(ws, wm)
        artifacts = await factory.create_runtime_child(
            parent,
            SubAgentRequirement(
                agent_name="LogSummarizer",
                agent_type="research",
                task_description="整理日志文件并统计错误数量",
                required_tools=["read"],
                expected_output="summary",
            ),
            depth=1,
        )
        return artifacts

    artifacts = asyncio.run(_legacy_stage())
    assert artifacts.source == "staged"
    store = StagingStore(configs / "staged_agents")
    sid = artifacts.staged_id
    assert artifacts.type_hash == store.get(sid).content_hash[:12]

    now = datetime.now()
    for _ in range(3):
        mark(store, sid, "ok", now)
    submit(store, sid, now)
    assert [e.id for e in pending(store)] == [sid]
    approve(store, sid, configs / "agent_types")

    catalog = load_catalog(configs / "agent_types")
    promoted = catalog.get(sid)
    assert promoted.command_level == "restricted"
    assert promoted.command_allowlist == ("python",)

    model = ResolvedModel(
        model_id="small-y",
        api_model="small-y",
        provider=ScriptedProvider([]),
        provider_name="x",
    )
    factory = AgentFactory(config_dir=configs)
    root = AgentConfig(
        name="Root",
        llm_config=LLMConfig(model="strong-x", stream=False, max_retries=0, max_tokens=4096),
        memory_config=MemoryConfig(
            enable_persistence=False, enable_session_save=False, enable_daily_log=False
        ),
    )
    executor = factory.create_executor(
        promoted, model, tmp_path / "exec_ws", root_config=root, tier="small"
    )
    names = sorted(tool.name for tool in executor.tools.list_tools())
    assert names == sorted(promoted.tools)
    auth = executor.tools.authorization
    assert auth is not None and auth.command_level == "restricted"
