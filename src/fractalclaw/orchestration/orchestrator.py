"""v2 编排：强模型规划、执行者执行，深度 1。

根节点在 `harness.protocol: v2` 下把控制交给 `V2Orchestrator.run`：
1. 规划：独立引擎、JSON 模式，代码校验；不合法重试一次，仍不合法退回根节点自己执行。
2. 派发：按依赖分波次，每次尝试一个新工作区（根工作区快照 + `CONTRACT.md`）。
3. 验收与修复：框架按验收条件判定；重试 → 升级到强模型 → 通用执行者接手。
4. 聚合：只把通过的那次尝试中声明的产物复制回根工作区。
"""

from __future__ import annotations

import json
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from fractalclaw.agent.harness_config import HarnessConfig
from fractalclaw.llm.engine import LLMEngine
from fractalclaw.monitor.events import (
    FALLBACK_PLAN_VALIDATION_FAILED,
    EventType,
    emit_agent_event,
    emit_fallback,
)

from .catalog import TypeCatalog, load_catalog
from .protocol import Plan, parse_and_validate
from .providers import ProviderResolver

if TYPE_CHECKING:
    from fractalclaw.agent.base import AgentContext, AgentResult, BaseAgent

REPO_CONFIGS = Path(__file__).resolve().parents[3] / "configs"
# 根工作区里由框架建立的目录：不列给规划者，也不复制进执行者工作区
FRAMEWORK_DIRS = frozenset({".monitor", ".harness", "memory", "agents", "__pycache__"})
MAX_LISTED_FILES = 200
PLAN_ATTEMPTS = 2

PLAN_EXAMPLE = {
    "protocol_version": 1,
    "interface_contract": (
        "stats.py 提供 mean(values: list[float]) -> float；"
        "report.py 调用 stats.mean，把结果写入 report.json，格式为 {\"mean\": 数值}"
    ),
    "subtasks": [
        {
            "id": "stats",
            "type": "code_write",
            "goal": "编写 stats.py，实现 mean 函数，空列表时抛出 ValueError",
            "depends_on": [],
            "outputs": ["stats.py"],
            "checks": [
                {"kind": "matches", "path": "stats.py", "pattern": r"def mean\("},
                {
                    "kind": "command",
                    "command": "python -c \"import stats; assert stats.mean([1, 2, 3]) == 2\"",
                    "timeout": 60,
                },
            ],
        },
        {
            "id": "report",
            "type": "code_write",
            "goal": "编写 report.py，读取 data.csv 的 value 列，调用 stats.mean，写出 report.json",
            "depends_on": ["stats"],
            "outputs": ["report.py", "report.json"],
            "checks": [
                {
                    "kind": "command",
                    "command": (
                        "python -c \"import json; "
                        "assert 'mean' in json.load(open('report.json', encoding='utf-8'))\""
                    ),
                    "timeout": 60,
                }
            ],
        },
    ],
}

PLANNER_PROMPT = """你是任务规划者。把用户的任务拆成交给执行者完成的子任务，只输出一个 JSON 对象（json），不要输出其他文字。

## 计划的字段
- protocol_version：固定为 1。
- interface_contract：字符串，子任务之间共享的接口约定（文件名、函数签名、数据格式）。每个执行者都会看到它，执行者之间不能交流，凡是跨子任务的约定都写在这里。没有共享接口时写空字符串。
- subtasks：子任务列表，至少一个。每个子任务：
  - id：子任务标识，简短、唯一。
  - type：执行者类型，必须取自下面的类型清单。
  - goal：要做什么，写清楚输入、输出和要求，执行者只看得到这段话、接口约定和工作区里的文件。
  - depends_on：依赖的子任务 id 列表。下游开始时，上游通过验收的产物已在工作区里。
  - outputs：这个子任务要产出的文件，工作区内的相对路径，至少一个。
  - checks：验收条件列表，由框架在执行者结束后执行，全部通过才算完成。三种：
    - {{"kind": "exists", "path": 相对路径}}：文件存在（框架已为每个 outputs 自动加上，不必再写）。
    - {{"kind": "matches", "path": 相对路径, "pattern": 正则}}：文件内容匹配正则。
    - {{"kind": "command", "command": 命令, "timeout": 秒数}}：在工作区运行命令，退出码为 0 才通过。命令不经过 shell，可执行文件只能是：{allowlist}。
    每个子任务至少要有一条 matches 或 command。

## 规则
- 能一个执行者做完的任务就只给一个子任务；只有确实独立或有清晰先后关系的部分才拆开。
- 没有依赖关系（直接或间接）的子任务不能声明相同的 outputs；要改同一个文件就合并，或用 depends_on 排出先后。
- 验收条件要能证明子任务真的完成了任务要求，优先用 command 运行代码检查行为和输出格式。
- 路径一律用工作区内的相对路径。

## 执行者类型
{types}

## 示例
{example}
"""  # noqa: E501


class V2Orchestrator:
    def __init__(
        self,
        agent: "BaseAgent",
        *,
        catalog: Optional[TypeCatalog] = None,
        resolver: Optional[ProviderResolver] = None,
        harness: Optional[HarnessConfig] = None,
        config_dir: Optional[Path] = None,
    ) -> None:
        config_dir = config_dir or REPO_CONFIGS
        self.agent = agent
        self.harness = harness or agent.config.harness_config or HarnessConfig(protocol="v2")
        self.catalog = catalog or load_catalog(config_dir / "agent_types")
        self.resolver = resolver or ProviderResolver.from_models_file(config_dir / "models.yaml")
        self.root_model = agent.llm.config.model
        root_provider = getattr(agent.llm, "_provider", None)
        if root_provider is not None:
            # 升级、接手用到的强模型与规划者是同一个提供方实例
            self.resolver.register(self.root_model, root_provider)
        workspace = agent.workspace_path
        self.root_workspace = Path(workspace) if workspace else Path(tempfile.mkdtemp(prefix="v2_"))

    # ---------------------------------------------------------------- 运行

    async def run(self, context: "AgentContext") -> "AgentResult":
        self.agent._attach_run_context(context)
        plan = await self.request_plan(context)
        if plan is None:
            return await self._fall_back_to_self_execution(context)
        raise NotImplementedError("派发尚未实现")

    # ---------------------------------------------------------------- 规划

    async def request_plan(self, context: "AgentContext") -> Optional[Plan]:
        """向强模型要计划。每次尝试是新对话；第二次带上第一次的全部错误原因。"""
        errors: list[str] = []
        for attempt in range(1, PLAN_ATTEMPTS + 1):
            engine = self._planner_engine()
            engine.set_system_prompt(self._planner_prompt())
            response = await engine.chat(self._planner_user_message(context.task, errors))
            result = parse_and_validate(
                response.content,
                self.catalog.ids(),
                self.harness.command_allowlist,
            )
            self._emit(
                EventType.PLAN_VALIDATED,
                success=result.ok,
                message=f"Plan attempt {attempt}: {'valid' if result.ok else 'invalid'}",
                metadata={
                    "attempt": attempt,
                    "errors": result.errors,
                    "subtasks": [s.id for s in result.plan.subtasks] if result.plan else [],
                },
            )
            if result.ok and result.plan is not None:
                return result.plan
            errors = result.errors
        return None

    def _planner_engine(self) -> LLMEngine:
        """规划用的独立引擎：根节点配置加 JSON 模式，根节点的提供方和运行上下文。"""
        root_llm = self.agent.llm
        config = replace(root_llm.config, response_format={"type": "json_object"})
        engine = LLMEngine(config, provider=getattr(root_llm, "_provider", None))
        engine.set_run_context(self.agent._run_context, self.agent.id)
        engine.set_callbacks(on_call=self.agent._on_llm_call)
        engine.set_harness_labels(role="planner", tier="strong")
        return engine

    def _planner_prompt(self) -> str:
        types = "\n".join(
            f"- {t.id}（{t.tier} 档）：{t.description}；工具：{', '.join(t.tools)}"
            for t in (self.catalog.get(i) for i in self.catalog.ids())
        )
        return PLANNER_PROMPT.format(
            allowlist="、".join(self.harness.command_allowlist),
            types=types,
            example=json.dumps(PLAN_EXAMPLE, ensure_ascii=False, indent=2),
        )

    def _planner_user_message(self, task: str, errors: list[str]) -> str:
        files = self.workspace_files()
        listing = "\n".join(f"- {f}" for f in files[:MAX_LISTED_FILES]) or "（空）"
        if len(files) > MAX_LISTED_FILES:
            listing += f"\n- ……另有 {len(files) - MAX_LISTED_FILES} 个文件未列出"
        parts = [f"## 任务\n{task}", f"## 工作区现有文件\n{listing}"]
        if errors:
            reasons = "\n".join(f"- {e}" for e in errors)
            parts.append(
                "## 上一次的计划不合法\n"
                f"原因如下，请修正后重新输出完整的计划 JSON：\n{reasons}"
            )
        return "\n\n".join(parts)

    def workspace_files(self) -> list[str]:
        """根工作区中的文件（相对路径，跳过框架目录）。"""
        root = self.root_workspace
        if not root.is_dir():
            return []
        files = []
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root)
            if rel.parts and rel.parts[0] in FRAMEWORK_DIRS:
                continue
            if path.is_file():
                files.append(rel.as_posix())
        return files

    # ---------------------------------------------------------------- 退回

    async def _fall_back_to_self_execution(self, context: "AgentContext") -> "AgentResult":
        """两次计划都不合法：根节点按 legacy 的自己执行完成任务，用完迭代次数算失败。"""
        agent = self.agent
        emit_fallback(
            FALLBACK_PLAN_VALIDATION_FAILED,
            "两次计划都未通过校验，根节点自己执行任务",
            agent=agent,
            task_id=agent._trace_task_id(),
        )
        previous = agent.config.iteration_limit_is_failure
        agent.config.iteration_limit_is_failure = True
        try:
            plan_result = await agent._plan_self_execution(context, "v2 计划未通过校验")
            result = await agent._execute_self(plan_result, context, [])
        finally:
            agent.config.iteration_limit_is_failure = previous
        result.metadata["v2_fallback"] = FALLBACK_PLAN_VALIDATION_FAILED
        return result

    # ---------------------------------------------------------------- 事件

    def _emit(
        self,
        event_type: EventType,
        *,
        success: Optional[bool] = None,
        message: str = "",
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        emit_agent_event(
            event_type,
            self.agent,
            task_id=self.agent._trace_task_id(),
            success=success,
            message=message,
            metadata=metadata or {},
        )
