"""v2 编排：强模型规划、执行者执行，深度 1。

根节点在 `harness.protocol: v2` 下把控制交给 `V2Orchestrator.run`：
1. 规划：独立引擎、JSON 模式，代码校验；不合法重试一次，仍不合法退回根节点自己执行。
2. 派发：按依赖分波次，每次尝试一个新工作区（根工作区快照 + `CONTRACT.md`）。
3. 验收与修复：框架按验收条件判定；重试 → 升级到强模型 → 通用执行者接手。
4. 聚合：只把通过的那次尝试中声明的产物复制回根工作区。
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, Union

from fractalclaw.agent.base import AgentContext as AgentContextType
from fractalclaw.agent.harness_config import HarnessConfig
from fractalclaw.common.governance import Authorization
from fractalclaw.common.run_context import RunStopped
from fractalclaw.llm.engine import LLMEngine
from fractalclaw.monitor.events import (
    FALLBACK_PLAN_VALIDATION_FAILED,
    EventType,
    emit_agent_event,
    emit_fallback,
)

from .catalog import GENERIC_TYPE, TypeCatalog, load_catalog
from .protocol import (
    CONTRACT_FILE,
    FRAMEWORK_DIRS,
    CommandCheck,
    ExistsCheck,
    MatchesCheck,
    Plan,
    Subtask,
    parse_and_validate,
)
from .providers import ProviderResolver, ProviderResolverError, ResolvedModel
from .verify import VerificationResult, verify

if TYPE_CHECKING:
    from fractalclaw.agent.base import AgentContext, AgentResult, BaseAgent

REPO_CONFIGS = Path(__file__).resolve().parents[3] / "configs"
# 根工作区里由框架建立的目录：不列给规划者，也不复制进执行者工作区
MAX_LISTED_FILES = 200
PLAN_ATTEMPTS = 2
# 思考模式的模型把思考 token 计入输出上限；4096 时思考用完、正文为空（见 verification.md 5.4）
PLANNER_MIN_MAX_TOKENS = 16384
FAILURE_OUTPUT_CHARS = 800

LEVEL_INITIAL = "initial"
LEVEL_RETRY = "retry"
LEVEL_ESCALATE = "escalate"
LEVEL_TAKEOVER = "takeover"

STATUS_PASSED = "passed"
STATUS_FAILED = "failed"
STATUS_SKIPPED = "skipped"

AnyCheck = Union[ExistsCheck, MatchesCheck, CommandCheck]


@dataclass
class Attempt:
    """一个子任务的一次尝试：一个新工作区、一个新执行者。"""

    subtask_id: str
    number: int
    level: str
    type_id: str
    tier: str
    model_id: str
    workspace: Path
    result: Optional["AgentResult"] = None
    verification: Optional[VerificationResult] = None
    report: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.verification is not None and self.verification.passed

    def summary(self) -> dict[str, Any]:
        return {
            "number": self.number,
            "level": self.level,
            "type": self.type_id,
            "tier": self.tier,
            "model": self.model_id,
            "workspace": str(self.workspace),
            "passed": self.passed,
            "report": self.report,
            "checks": [r.to_dict() for r in self.verification.results]
            if self.verification
            else [],
        }


@dataclass
class SubtaskOutcome:
    subtask: Subtask
    status: str = "pending"
    attempts: list[Attempt] = field(default_factory=list)
    finished_at: float = 0.0

    @property
    def passed_attempt(self) -> Optional[Attempt]:
        return next((a for a in self.attempts if a.passed), None)

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.subtask.id,
            "type": self.subtask.type,
            "status": self.status,
            "attempts": [a.summary() for a in self.attempts],
        }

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
- matches 只用来确认文件里有某个关键标识，不要用正则限定写法：不要写括号、冒号、空格数、引号种类等（例如类可以写成 `class X:` 也可以写成 `class X(Base):`，函数的参数和注解写法也不一样）；要检查行为就用 command。
- 路径一律用工作区内的相对路径。

## 执行者类型
{types}

## 示例
{example}
"""  # noqa: E501


def _skip_symlinks(directory: str, names: list[str]) -> list[str]:
    return [n for n in names if os.path.islink(os.path.join(directory, n))]


def _inside(path: Path, root: Path) -> bool:
    """路径本身不是符号链接，且解析后仍在 root 内。"""
    if path.is_symlink():
        return False
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _environment_failed(attempt: "Attempt") -> bool:
    return attempt.verification is not None and attempt.verification.environment_error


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
        self.config_dir = config_dir
        self.agent = agent
        self._plan: Optional[Plan] = None
        self.models: dict[str, ResolvedModel] = {}
        self.outcomes: dict[str, SubtaskOutcome] = {}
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
        self._plan = plan
        try:
            self.models = self._resolve_tier_models()
        except ProviderResolverError as exc:
            return self._failed_result(f"v2 运行无法开始：{exc}")

        self.outcomes = {s.id: SubtaskOutcome(subtask=s) for s in plan.subtasks}
        semaphore = asyncio.Semaphore(self.harness.max_parallel)
        for wave in self.waves(plan):
            runnable = []
            for subtask in wave:
                outcome = self.outcomes[subtask.id]
                failed_deps = [
                    d for d in subtask.depends_on if self.outcomes[d].status != STATUS_PASSED
                ]
                if failed_deps:
                    outcome.status = STATUS_SKIPPED
                    continue
                runnable.append(outcome)
            tasks = [asyncio.ensure_future(self._guarded(semaphore, o, context)) for o in runnable]
            try:
                await asyncio.gather(*tasks)
            except BaseException:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                raise
            self._aggregate(runnable)
        return self._final_result()

    @property
    def plan(self) -> Plan:
        if self._plan is None:
            raise RuntimeError("计划尚未通过校验")
        return self._plan

    # ---------------------------------------------------------------- 派发

    @staticmethod
    def waves(plan: Plan) -> list[list[Subtask]]:
        """按依赖分层：没有依赖的在第 0 层，其余在所有上游的下一层。计划已校验无环。"""
        level: dict[str, int] = {}

        def depth(s: Subtask) -> int:
            if s.id not in level:
                level[s.id] = 1 + max((depth(plan.get(d)) for d in s.depends_on), default=-1)
            return level[s.id]

        for s in plan.subtasks:
            depth(s)
        layers: list[list[Subtask]] = [[] for _ in range(max(level.values()) + 1)]
        for s in plan.subtasks:
            layers[level[s.id]].append(s)
        return layers

    def _resolve_tier_models(self) -> dict[str, ResolvedModel]:
        tiers = self.resolver.tier_models(self.harness, self.root_model)
        unset = [t for t in ("strong", "small") if not self.harness.models.get(t)]
        if unset:
            self._emit(
                EventType.AUDIT,
                message="Harness tier models defaulted",
                metadata={
                    "kind": "harness_tier_defaults",
                    "unset_tiers": unset,
                    "tier_models": tiers,
                },
            )
        return {tier: self.resolver.resolve(model_id) for tier, model_id in tiers.items()}

    async def _guarded(
        self, semaphore: asyncio.Semaphore, outcome: SubtaskOutcome, context: "AgentContext"
    ) -> None:
        async with semaphore:
            await self._run_subtask(outcome, context)
        outcome.finished_at = time.monotonic()

    async def _run_subtask(self, outcome: SubtaskOutcome, context: "AgentContext") -> None:
        """一次初始尝试，未通过时依次修复，任一级通过即停：

        1. 重试：同类型同档位，最多 `retry_limit` 次，任务说明附上一次的失败信息；
        2. 升级：同类型换强模型，不附小模型的任何历史和失败信息（档位本来就是强的跳过）；
        3. 接手：通用执行者、强模型，附完整计划和最近一次的失败信息。
        """
        subtask = outcome.subtask
        agent_type = self.catalog.get(subtask.type)
        last = await self._attempt(outcome, LEVEL_INITIAL, agent_type.id, agent_type.tier, context)
        for _ in range(self.harness.retry_limit):
            # 操作系统层面的失败（I-010）：修复无法解决，立即停止，不重试、不升级、不接手
            if last.passed or _environment_failed(last):
                break
            last = await self._attempt(
                outcome, LEVEL_RETRY, agent_type.id, agent_type.tier, context,
                [self._failure_section(last)],
            )
        if not last.passed and not _environment_failed(last) and agent_type.tier != "strong":
            self._emit_escalation(subtask, last, LEVEL_ESCALATE)
            last = await self._attempt(outcome, LEVEL_ESCALATE, agent_type.id, "strong", context)
        if not last.passed and not _environment_failed(last):
            self._emit_escalation(subtask, last, LEVEL_TAKEOVER)
            last = await self._attempt(
                outcome, LEVEL_TAKEOVER, GENERIC_TYPE, "strong", context,
                [self._plan_section(subtask), self._failure_section(last)],
            )
        outcome.status = STATUS_PASSED if last.passed else STATUS_FAILED

    def _emit_escalation(self, subtask: Subtask, last: Attempt, to_level: str) -> None:
        self._emit(
            EventType.REPAIR_ESCALATED,
            message=f"Subtask {subtask.id}: {last.level} -> {to_level}",
            metadata={
                "subtask": subtask.id,
                "from_level": last.level,
                "to_level": to_level,
                "attempts_so_far": last.number,
            },
        )

    @staticmethod
    def _failure_section(attempt: Attempt) -> str:
        lines = ["## 上一次尝试未通过验收", "未通过的检查："]
        failures = attempt.verification.failures() if attempt.verification else []
        for failure in failures:
            lines.append(f"- {failure.check}：{failure.detail}")
            if failure.output.strip():
                tail = failure.output.strip()[-FAILURE_OUTPUT_CHARS:]
                lines.append("  输出末尾：\n" + "\n".join(f"    {x}" for x in tail.splitlines()))
        blocked = attempt.report.get("blocked_reason")
        if blocked:
            lines.append(f"上一次执行者的受阻原因：{blocked}")
        lines.append("这次是在一个新的工作区重新开始，上一次写的文件不在这里。")
        return "\n".join(lines)

    def _plan_section(self, subtask: Subtask) -> str:
        plan_json = json.dumps(self.plan.model_dump(), ensure_ascii=False, indent=2)
        return (
            f"## 完整计划（供理解上下文；你只负责子任务 {subtask.id}）\n"
            f"```json\n{plan_json}\n```"
        )

    async def _attempt(
        self,
        outcome: SubtaskOutcome,
        level: str,
        type_id: str,
        tier: str,
        context: "AgentContext",
        extra_sections: Optional[list[str]] = None,
    ) -> Attempt:
        """一次尝试：新工作区（根工作区快照 + CONTRACT.md）、新执行者，结束后由框架验收。"""
        self.agent._checkpoint()
        subtask = outcome.subtask
        model = self.models[tier]
        number = len(outcome.attempts) + 1
        workspace = self._attempt_workspace(subtask.id, number, level)
        attempt = Attempt(
            subtask_id=subtask.id,
            number=number,
            level=level,
            type_id=type_id,
            tier=tier,
            model_id=model.model_id,
            workspace=workspace,
        )
        outcome.attempts.append(attempt)

        agent_type = self.catalog.get(type_id)
        if type_id == GENERIC_TYPE:
            self._emit(
                EventType.GENERIC_EXECUTOR_USED,
                message=f"Generic executor for {subtask.id}",
                metadata={"subtask": subtask.id, "level": level, "model": model.model_id},
            )
        brief = self.render_brief(subtask, extra_sections or [])
        executor = self._factory().create_executor(
            agent_type,
            model,
            workspace,
            root_config=self.agent.config,
            tier=tier,
            parent_authorization=self._root_authorization(),
        )
        self.agent.add_child(executor)
        run_context = self.agent._run_context
        executor_context = AgentContextType(
            task=brief,
            parent_id=self.agent.id,
            depth=1,
            task_id=context.task_id,
            metadata={
                "run_context": run_context,
                "branch_path": f"root/{subtask.id}",
            },
        )
        from fractalclaw.agent.base import AgentResult

        try:
            attempt.result = await executor.run_as_executor(executor_context)
        except RunStopped:
            raise
        except Exception as exc:  # noqa: BLE001 - 模型服务错误要进入修复阶梯，不能中止整个运行
            attempt.result = AgentResult(
                success=False,
                output="",
                error=f"执行者运行出错：{type(exc).__name__}: {exc}",
                metadata={"run_status": "failed", "termination_reason": "executor_error"},
            )
        self.agent._checkpoint()

        attempt.verification = await verify(self._checks_for(subtask), workspace)
        attempt.report = self._report(subtask, attempt)
        self._emit(
            EventType.TASK_VERIFIED,
            success=attempt.passed,
            message=f"Subtask {subtask.id} attempt {number} ({level}): "
            f"{'passed' if attempt.passed else 'failed'}",
            metadata={
                "subtask": subtask.id,
                "attempt": number,
                "level": level,
                "type": type_id,
                "tier": tier,
                "model": model.model_id,
                "passed": attempt.passed,
                "checks": [r.to_dict() for r in attempt.verification.results],
                "environment_error": attempt.verification.environment_error,
                "report_status": attempt.report.get("status"),
            },
        )
        return attempt

    def _checks_for(self, subtask: Subtask) -> list[AnyCheck]:
        defaults = self.catalog.get(subtask.type).default_checks_for(subtask.outputs)
        return [*subtask.all_checks(), *defaults]

    def _root_authorization(self) -> Authorization:
        """根节点的授权上限：路径为根工作区，命令级别与白名单取自 harness.ceiling（静态配置）。"""
        ceiling = self.harness.ceiling
        root = str(Path(self.root_workspace).resolve())
        return Authorization(
            mode=self._factory()._build_governance_config().mode,
            readable=(root,),
            writable=(root,),
            command_level=ceiling.command_level,
            command_allowlist=ceiling.command_allowlist,
        )

    def _factory(self) -> Any:
        factory = getattr(self.agent, "_factory", None)
        if factory is None:
            from fractalclaw.agent.factory import AgentFactory

            factory = AgentFactory(config_dir=self.config_dir)
            self.agent._factory = factory
        return factory

    def _attempt_workspace(self, subtask_id: str, number: int, level: str) -> Path:
        run_id = self.agent._run_context.run_id if self.agent._run_context else "run"
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", f"{run_id}")
        safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", subtask_id)
        target = self.root_workspace / ".harness" / safe / safe_id / f"{number:02d}-{level}"
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        for entry in self.root_workspace.iterdir():
            if entry.name in FRAMEWORK_DIRS or entry.is_symlink():
                continue
            if entry.is_dir():
                shutil.copytree(entry, target / entry.name, ignore=_skip_symlinks)
            else:
                shutil.copy2(entry, target / entry.name)
        contract = self.plan.interface_contract.strip() or "（本计划没有跨子任务的接口约定）"
        (target / CONTRACT_FILE).write_text(f"# 接口约定\n\n{contract}\n", encoding="utf-8")
        return target

    def render_brief(self, subtask: Subtask, extra_sections: list[str]) -> str:
        """任务说明：按子任务字段固定渲染，不调用模型。"""
        outputs = "\n".join(f"- {p}" for p in subtask.outputs)
        checks = "\n".join(f"- {c.describe()}" for c in self._checks_for(subtask))
        contract = self.plan.interface_contract.strip() or "（无）"
        files = self.workspace_files()
        listing = "\n".join(f"- {f}" for f in files[:MAX_LISTED_FILES]) or "（空）"
        sections = [
            f"# 子任务 {subtask.id}",
            f"## 目标\n{subtask.goal}",
            f"## 要产出的文件\n{outputs}",
            f"## 验收条件（你结束后由框架在工作区执行，全部通过才算完成）\n{checks}",
            f"## 接口约定（也在工作区的 {CONTRACT_FILE}）\n{contract}",
            f"## 工作区中已有的文件\n{listing}",
            *extra_sections,
        ]
        return "\n\n".join(sections)

    def _report(self, subtask: Subtask, attempt: Attempt) -> dict[str, Any]:
        """节点报告：由框架根据终止原因和工作区事实生成，不让执行者写。"""
        from fractalclaw.agent.base import RUN_STOPPED_STATUSES, TERMINATION_MAX_ITERATIONS

        result = attempt.result
        assert result is not None
        termination = result.metadata.get("termination_reason")
        run_status = result.metadata.get("run_status")
        if result.success:
            status, blocked = "completed", None
        elif run_status in RUN_STOPPED_STATUSES:
            status, blocked = "stopped", str(run_status)
        else:
            status = "blocked"
            if termination == TERMINATION_MAX_ITERATIONS:
                blocked = "达到迭代上限"
            else:
                blocked = result.error or str(termination or "未知原因")
        return {
            "status": status,
            "termination_reason": termination,
            "executor_success": result.success,
            "outputs_present": [
                p for p in subtask.outputs if (attempt.workspace / p).is_file()
            ],
            "conclusion": result.output,
            "blocked_reason": blocked,
        }

    # ---------------------------------------------------------------- 聚合与结果

    def _aggregate(self, outcomes: list[SubtaskOutcome]) -> None:
        """把本波次通过的子任务声明的产物，从通过的那次尝试复制进根工作区。"""
        copied: dict[str, str] = {}
        for outcome in sorted(outcomes, key=lambda o: o.finished_at):
            attempt = outcome.passed_attempt
            if outcome.status != STATUS_PASSED or attempt is None:
                continue
            for path in outcome.subtask.outputs:
                if path in copied:
                    self._emit(
                        EventType.PROTOCOL_VIOLATION,
                        success=False,
                        message=f"Same output {path} from {copied[path]} and {outcome.subtask.id}",
                        metadata={
                            "violation": "same_wave_output_overlap",
                            "path": path,
                            "kept": copied[path],
                            "dropped": outcome.subtask.id,
                        },
                    )
                    continue
                source = attempt.workspace / path
                target = self.root_workspace / path
                target.parent.mkdir(parents=True, exist_ok=True)
                if not _inside(source, attempt.workspace) or not _inside(
                    target.parent, self.root_workspace
                ):
                    self._emit(
                        EventType.PROTOCOL_VIOLATION,
                        success=False,
                        message=f"Output {path} resolves outside its workspace",
                        metadata={"violation": "output_outside_workspace", "path": path},
                    )
                    continue
                shutil.copy2(source, target)
                copied[path] = outcome.subtask.id

    def _final_result(self) -> "AgentResult":
        from fractalclaw.agent.base import AgentResult

        outcomes = list(self.outcomes.values())
        failed = [o.subtask.id for o in outcomes if o.status == STATUS_FAILED]
        skipped = [o.subtask.id for o in outcomes if o.status == STATUS_SKIPPED]
        conclusions = []
        for o in outcomes:
            attempt = o.passed_attempt or (o.attempts[-1] if o.attempts else None)
            conclusion = attempt.report.get("conclusion") if attempt else None
            conclusions.append(f"[{o.subtask.id}] {o.status}: {conclusion or ''}".rstrip())
        error = None
        if failed or skipped:
            parts = []
            if failed:
                parts.append(f"未通过验收的子任务：{', '.join(failed)}")
            if skipped:
                parts.append(f"因上游失败而跳过的子任务：{', '.join(skipped)}")
            error = "；".join(parts)
        return AgentResult(
            success=not failed and not skipped,
            output="\n".join(conclusions),
            iterations=sum(len(o.attempts) for o in outcomes),
            error=error,
            metadata={
                "execution_mode": "v2",
                "termination_reason": "v2_plan_finished",
                "v2": {
                    "subtasks": [o.summary() for o in outcomes],
                    "interface_contract": self.plan.interface_contract,
                },
            },
        )

    def _failed_result(self, error: str) -> "AgentResult":
        from fractalclaw.agent.base import AgentResult

        return AgentResult(
            success=False,
            output="",
            error=error,
            metadata={"execution_mode": "v2", "termination_reason": "v2_config_error"},
        )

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
        config = replace(
            root_llm.config,
            response_format={"type": "json_object"},
            max_tokens=max(root_llm.config.max_tokens, PLANNER_MIN_MAX_TOKENS),
        )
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
