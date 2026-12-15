"""暂存子节点的受限命令执行（agent-staging 规格）：白名单外拒绝，非暂存节点不受影响。"""

import asyncio
import shutil
from pathlib import Path

import yaml

from fractalclaw.agent.base import AgentConfig, AgentRole, SubAgentRequirement
from fractalclaw.agent.factory import AgentFactory
from fractalclaw.llm import LLMConfig
from fractalclaw.scheduler.agent_workspace import AgentWorkspaceManager
from fractalclaw.tools.manager import ToolStatus

REAL_CONFIGS = Path(__file__).parent.parent / "configs"


class _Provider:
    async def complete(self, messages, config, tools=None):
        raise NotImplementedError

    async def stream(self, messages, config, tools=None):
        if False:
            yield ""


def _configs(tmp_path, enabled):
    target = tmp_path / "configs"
    shutil.copytree(REAL_CONFIGS, target, ignore=shutil.ignore_patterns("agents", "staged_agents"))
    settings = target / "settings.yaml"
    data = yaml.safe_load(settings.read_text(encoding="utf-8")) or {}
    data["staging"] = {"enabled": enabled}
    settings.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return target


async def _child(tmp_path, enabled, stored=None):
    target = _configs(tmp_path, enabled)
    wm = AgentWorkspaceManager(tmp_path / "ws")
    factory = AgentFactory(config_dir=target, llm_provider=_Provider(), workspace_manager=wm)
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
    req = SubAgentRequirement(
        agent_name="Summarizer",
        agent_type="research",
        task_description="整理日志文件并统计错误数量",
        required_tools=["read", "bash"],
        expected_output="x",
        stored_agent=stored,
    )
    artifacts = await factory.create_runtime_child(parent, req, depth=1)
    return artifacts


def test_staged_child_denies_non_allowlisted_command(tmp_path):
    async def _run():
        artifacts = await _child(tmp_path, enabled=True)
        assert artifacts.source == "staged"
        call = await artifacts.agent.tools.execute("bash", {"command": "curl http://example.com"})
        assert call.result is not None and "拒绝" in call.result.output

    asyncio.run(_run())


def test_staged_child_runs_allowlisted_python(tmp_path):
    async def _run():
        artifacts = await _child(tmp_path, enabled=True)
        call = await artifacts.agent.tools.execute("bash", {"command": "python -c \"print(7)\""})
        assert call.status == ToolStatus.SUCCESS
        assert "7" in call.result.output

    asyncio.run(_run())


def test_generated_child_with_staging_off_is_not_denied(tmp_path):
    async def _run():
        artifacts = await _child(tmp_path, enabled=False)
        assert artifacts.source == "generated"
        # 非暂存节点不附加授权，行为与之前一致（只审计）
        assert artifacts.agent.tools.authorization is None

    asyncio.run(_run())
