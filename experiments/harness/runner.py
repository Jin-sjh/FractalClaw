"""批量运行器：每个任务、每个对照组一次运行，各有独立的工作区根和追踪。

运行经 `Scheduler` 执行；结束后只按任务的验收条件判定成败（不采用 Agent 自报的结果）。
运行异常、超出预算、被取消都计为失败。某个任务出错不中断批量运行。
"""

from __future__ import annotations

import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from fractalclaw.agent.base import Agent, AgentConfig
from fractalclaw.monitor.trace_cli import load_events
from fractalclaw.scheduler.scheduler import Scheduler, SchedulerConfig

from .groups import GroupConfig, GroupSet
from .taskset import ExperimentTask, evaluate_task

logger = logging.getLogger(__name__)

# 由对照组、任务和 Scheduler 给出的根节点配置构造根节点
AgentBuilder = Callable[[GroupConfig, ExperimentTask, AgentConfig], Agent]

STOPPED_STATUSES = ("cancelled", "budget_exceeded")


@dataclass
class TaskRunResult:
    group: str
    task_id: str
    run_id: Optional[str]
    success: bool
    agent_success: Optional[bool]
    run_status: Optional[str]
    checks: list[dict[str, Any]] = field(default_factory=list)
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    unknown_cost_calls: int = 0
    duration: float = 0.0
    error: Optional[str] = None
    workspace_root: Optional[str] = None
    workspace: Optional[str] = None
    events_file: Optional[str] = None
    # v2 路径的计数（见 metrics.collect_v2_stats）；非 v2 运行和旧结果文件为 None
    v2: Optional[dict[str, Any]] = None
    # 运行分类（见 metrics.collect_run_class）：staged、promoted 或 None；旧结果文件为 None
    run_class: Optional[str] = None
    # 运行中出现操作系统层面的失败（如 0xC0000142，I-010）：这次运行不可用于比较，success 为 False
    environment_error: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class _BuilderFactory:
    """把构造函数包装成 Scheduler 需要的 agent_factory。"""

    def __init__(self, builder: AgentBuilder, group: GroupConfig, task: ExperimentTask):
        self._builder = builder
        self._group = group
        self._task = task

    def set_workspace_manager(self, manager: Any) -> None:
        pass

    def create_from_config(self, config: AgentConfig) -> Agent:
        return self._builder(self._group, self._task, config)


def _run_finished(events_file: Path) -> dict[str, Any]:
    if not events_file.exists():
        return {}
    for event in reversed(load_events(events_file)):
        if event.get("event_type") == "run_finished":
            return event.get("metadata") or {}
    return {}


def _environment_in_events(events_file: Path) -> bool:
    """v2 路径的验收事件里有环境错误（见 orchestrator 的 environment_error）。"""
    if not events_file.exists():
        return False
    return any(
        event.get("event_type") == "task_verified"
        and (event.get("metadata") or {}).get("environment_error")
        for event in load_events(events_file)
    )


def _run_class(events_file: Path) -> Optional[str]:
    from .metrics import collect_run_class

    return collect_run_class(load_events(events_file))


def _v2_stats(events_file: Path) -> Optional[dict[str, Any]]:
    from .metrics import collect_v2_stats

    if not events_file.exists():
        return None
    return collect_v2_stats(load_events(events_file))


class ExperimentRunner:
    def __init__(self, groups: GroupSet, agent_builder: AgentBuilder, output_root: str | Path):
        self.groups = groups
        self.agent_builder = agent_builder
        self.output_root = Path(output_root)

    async def run_one(self, group: GroupConfig, task: ExperimentTask) -> TaskRunResult:
        workspace_root = self.output_root / group.name / task.id
        workspace_root.mkdir(parents=True, exist_ok=True)
        scheduler = Scheduler(
            SchedulerConfig(
                workspace_root=str(workspace_root),
                budget=dict(group.budget),
                settings={
                    "experiment": {**group.to_dict(), "task_id": task.id, "split": task.split}
                },
            )
        )
        scheduler.set_agent_factory(_BuilderFactory(self.agent_builder, group, task))
        project = scheduler.create_project(task.text, name=task.id)
        run_id = project.id

        started = time.monotonic()
        agent_success: Optional[bool] = None
        run_status: Optional[str] = None
        error: Optional[str] = None
        try:
            result = await scheduler.execute_task(run_id)
            agent_success = result.success
            run_status = result.metadata.get("run_status")
            if run_status in STOPPED_STATUSES:
                error = result.error
        except Exception as exc:  # 单个任务出错不中断批量运行
            logger.warning(
                "Task %s in group %s failed with exception: %s", task.id, group.name, exc
            )
            error = f"{type(exc).__name__}: {exc}"
            run_status = "failed"
        duration = time.monotonic() - started

        evaluation = evaluate_task(task, project.workspace_path)
        events_file = workspace_root / ".monitor" / f"{run_id}_events.jsonl"
        totals = _run_finished(events_file).get("totals") or {}

        v2_stats = _v2_stats(events_file)
        run_class = _run_class(events_file)
        environment_error = evaluation.environment_error or _environment_in_events(events_file)
        success = (
            evaluation.passed
            and error is None
            and run_status not in STOPPED_STATUSES
            and not environment_error
        )
        return TaskRunResult(
            group=group.name,
            task_id=task.id,
            run_id=run_id,
            success=success,
            agent_success=agent_success,
            run_status=run_status,
            checks=evaluation.checks,
            environment_error=environment_error,
            calls=int(totals.get("calls") or 0),
            input_tokens=int(totals.get("input_tokens") or 0),
            output_tokens=int(totals.get("output_tokens") or 0),
            cost=float(totals.get("cost") or 0.0),
            unknown_cost_calls=int(totals.get("unknown_cost_calls") or 0),
            duration=duration,
            error=error,
            workspace_root=str(workspace_root),
            workspace=project.workspace_path,
            events_file=str(events_file),
            run_class=run_class,
            v2=v2_stats,
        )

    async def run(
        self,
        tasks: list[ExperimentTask],
        group_names: Optional[list[str]] = None,
    ) -> list[TaskRunResult]:
        """按组依次运行全部任务。结果顺序：组在外、任务在内。"""
        results: list[TaskRunResult] = []
        for group in self.groups.select(group_names):
            for task in tasks:
                results.append(await self._run_one_guarded(group, task))
        return results

    async def _run_one_guarded(self, group: GroupConfig, task: ExperimentTask) -> TaskRunResult:
        """运行一个任务；run_one 本身出错（建目录、验收、读事件文件等）时记为失败，不中断整批。"""
        try:
            return await self.run_one(group, task)
        except Exception as exc:
            logger.warning("Task %s in group %s could not be run: %s", task.id, group.name, exc)
            return TaskRunResult(
                group=group.name,
                task_id=task.id,
                run_id=None,
                success=False,
                agent_success=None,
                run_status="failed",
                error=f"{type(exc).__name__}: {exc}",
                workspace_root=str(self.output_root / group.name / task.id),
            )
