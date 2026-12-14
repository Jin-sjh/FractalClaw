"""v2 编排测试的共用构造：根节点、编排器、计划和按子任务分派回复的提供方。"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, Optional

from fractalclaw.agent.base import AgentConfig, AgentContext, AgentRole, BaseAgent
from fractalclaw.agent.harness_config import HarnessConfig
from fractalclaw.common.run_context import RunContext
from fractalclaw.llm import LLMConfig
from fractalclaw.llm.engine import LLMEngine, LLMResponse, Message, MessageRole
from fractalclaw.llm.model_profile import ModelRegistry
from fractalclaw.memory.manager import MemoryManager
from fractalclaw.memory.models import MemoryConfig
from fractalclaw.orchestration.catalog import load_catalog
from fractalclaw.orchestration.orchestrator import V2Orchestrator
from fractalclaw.orchestration.providers import ProviderResolver
from fractalclaw.tools.manager import ToolManager
from tests.fakes import ScriptedProvider, text, tool_call

REPO_CONFIGS = Path(__file__).parent.parent / "configs"
STRONG = "strong-x"
SMALL = "small-y"


class RoutedProvider(ScriptedProvider):
    """按第一条用户消息里出现的标记选择脚本；同一提供方可同时服务多个执行者。

    routes：标记 → 回复列表。没有标记命中时用 default 脚本。记录每次调用的开始、结束时间。
    """

    def __init__(
        self,
        routes: Optional[dict[str, list[Any]]] = None,
        default: Optional[list[Any]] = None,
        delay: float = 0.0,
    ) -> None:
        super().__init__(list(default or []))
        self.routes = {k: list(v) for k, v in (routes or {}).items()}
        self.delay = delay
        self.intervals: list[tuple[str, float, float]] = []

    def _route(self, messages: list[Message]) -> Optional[str]:
        first_user = next((m.content or "" for m in messages if m.role == MessageRole.USER), "")
        for marker in self.routes:
            if marker in first_user:
                return marker
        return None

    async def complete(self, messages, config, tools=None) -> LLMResponse:
        marker = self._route(messages)
        started = time.monotonic()
        if self.delay:
            await asyncio.sleep(self.delay)
        if marker is None:
            response = self._next(messages, tools, config)
        else:
            self.calls.append(list(messages))
            self.tools_seen.append(tools)
            self.configs_seen.append(config)
            script = self.routes[marker]
            if not script:
                raise AssertionError(f"路由 {marker} 的脚本已用完")
            response = script.pop(0)
            if isinstance(response, BaseException):
                raise response
        self.intervals.append((marker or "", started, time.monotonic()))
        return response


def make_root(
    provider, workspace: Path, *, harness: Optional[HarnessConfig] = None, tools=()
):
    config = AgentConfig(
        name="Root",
        role=AgentRole.ROOT,
        llm_config=LLMConfig(model=STRONG, stream=False, max_retries=0),
        memory_config=MemoryConfig(
            enable_persistence=False, enable_session_save=False, enable_daily_log=False
        ),
        harness_config=harness
        or HarnessConfig(protocol="v2", models={"strong": None, "small": SMALL}),
        enable_reflection=False,
    )
    engine = LLMEngine(config.llm_config, provider=provider)
    tool_manager = ToolManager()
    for tool in tools:
        tool_manager.register_tool(tool)
    agent = BaseAgent(
        config,
        llm_engine=engine,
        memory_manager=MemoryManager(config.memory_config),
        tool_manager=tool_manager,
    )
    workspace.mkdir(parents=True, exist_ok=True)
    agent.set_workspace(workspace, None)
    return agent


def make_orchestrator(agent, small_provider, catalog=None):
    resolver = ProviderResolver(ModelRegistry())
    resolver.register(SMALL, small_provider)
    return V2Orchestrator(
        agent,
        catalog=catalog or load_catalog(REPO_CONFIGS / "agent_types"),
        resolver=resolver,
    )


def context(task: str = "THE-TASK", run_id: str = "t1", run_context: Optional[RunContext] = None):
    return AgentContext(
        task=task, metadata={"run_context": run_context or RunContext(run_id=run_id)}
    )


def subtask(
    id_: str,
    outputs: list[str],
    *,
    depends_on: tuple[str, ...] = (),
    type_: str = "code_write",
    goal: Optional[str] = None,
    checks: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    return {
        "id": id_,
        "type": type_,
        "goal": goal or f"GOAL-{id_.upper()}",
        "depends_on": list(depends_on),
        "outputs": outputs,
        "checks": checks
        if checks is not None
        else [{"kind": "matches", "path": outputs[0], "pattern": f"ok-{id_}"}],
    }


def plan_text(*subtasks, contract: str = "CONTRACT-TEXT") -> LLMResponse:
    return text(
        json.dumps(
            {"protocol_version": 1, "interface_contract": contract, "subtasks": list(subtasks)}
        )
    )


def writes(path: str, content: str, final: str = "done") -> list[LLMResponse]:
    """执行者脚本：写一个文件，然后给出最终回复。"""
    return [tool_call("write", {"file_path": path, "content": content}), text(final)]


def user_text(messages) -> str:
    return "\n".join(m.content or "" for m in messages if m.role == MessageRole.USER)
