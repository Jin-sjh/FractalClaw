"""Event collection system for FractalClaw monitoring."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import uuid
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


class EventType(Enum):
    """Types of monitoring events."""

    TASK_STARTED = "task_started"
    TASK_COMPLETED = "task_completed"
    TASK_FAILED = "task_failed"

    AGENT_SPAWNED = "agent_spawned"
    AGENT_STATE_CHANGED = "agent_state_changed"
    AGENT_DESTROYED = "agent_destroyed"

    WAVE_STARTED = "wave_started"
    WAVE_FINISHED = "wave_finished"

    TOOL_CALLED = "tool_called"
    TOOL_RESULT = "tool_result"

    DELEGATION_DECISION = "delegation_decision"
    DELEGATION_CREATED = "delegation_created"
    DELEGATION_REJECTED = "delegation_rejected"
    DELEGATION_RESULT = "delegation_result"

    PLAN_CREATED = "plan_created"
    PLAN_RESULT = "plan_result"
    REPLAN_TRIGGERED = "replan_triggered"

    DELEGATION_DOWNGRADED = "delegation_downgraded"

    ITERATION_COMPLETED = "iteration_completed"

    # 执行追踪（execution-trace）
    LLM_CALL = "llm_call"
    RUN_FINISHED = "run_finished"
    FALLBACK = "fallback"
    AUDIT = "audit"
    NODE_FINISHED = "node_finished"

    # v2 执行路径（planner-executor-path）
    PLAN_VALIDATED = "plan_validated"
    TASK_VERIFIED = "task_verified"
    REPAIR_ESCALATED = "repair_escalated"
    GENERIC_EXECUTOR_USED = "generic_executor_used"
    PROTOCOL_VIOLATION = "protocol_violation"


@dataclass
class FractalEvent:
    """A structured event for monitoring visualization."""

    event_type: EventType
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    event_id: str = field(default_factory=lambda: f"evt_{uuid.uuid4().hex[:8]}")
    task_id: Optional[str] = None
    agent_id: Optional[str] = None
    agent_name: Optional[str] = None
    agent_role: Optional[str] = None
    parent_agent_id: Optional[str] = None
    depth: int = 0
    branch_path: str = "root"
    state: Optional[str] = None
    tool_name: Optional[str] = None
    wave_id: Optional[str] = None
    success: Optional[bool] = None
    message: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    # 步骤标识（一次模型调用或工具调用）和完整内容在内容存储中的位置；旧事件没有这两个字段
    span_id: Optional[str] = None
    content_ref: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["event_type"] = self.event_type.value
        return data

    def to_jsonl(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False) + "\n"


_EVENT_FIELDS = {f.name for f in fields(FractalEvent)}

# 兜底点代码（fallback 事件 metadata["fallback"]）
FALLBACK_PLAN_PARSE_FAILED = "plan_parse_failed"
FALLBACK_CONFIG_GENERATION = "config_generation_fallback"
FALLBACK_TOOL_ARGS_INVALID_JSON = "tool_args_invalid_json"
FALLBACK_OUTPUT = "output_fallback"
FALLBACK_UNKNOWN_TOOL_SKIPPED = "unknown_tool_skipped"
FALLBACK_TRACE_WRITE_FAILED = "trace_write_failed"
FALLBACK_PLAN_VALIDATION_FAILED = "plan_validation_failed"


class EventCollector:
    """Collects and persists fractal events for monitoring."""

    def __init__(
        self,
        workspace_root: Path,
        buffer_size: int = 1,
        flush_interval: float = 0.5,
    ):
        self.workspace_root = Path(workspace_root)
        self._buffer: list[FractalEvent] = []
        self._buffer_size = buffer_size
        self._flush_interval = flush_interval
        self._lock = threading.Lock()
        self._task: Optional[asyncio.Task] = None
        self._shutdown = False
        self._event_file: Optional[Path] = None
        self._task_id: Optional[str] = None
        self._callbacks: list[callable] = []
        # 追踪写入失败的次数：事件文件写入失败（按批次计）、事件回调抛出异常
        self.write_failures = 0
        self.callback_failures = 0
        # 尚未补报的写入失败：恢复写入后以一条 fallback 事件补发
        self._unreported_write_failures = 0
        self._lost_events = 0

    @property
    def failures(self) -> int:
        """追踪写入失败的总次数；大于 0 表示这次运行的追踪不完整。"""
        return self.write_failures + self.callback_failures

    def add_callback(self, callback: callable) -> None:
        """Add a callback to be called on every event."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: callable) -> None:
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def set_task(self, task_id: str) -> None:
        """Set the current task and create event file."""
        monitor_dir = self.workspace_root / ".monitor"
        monitor_dir.mkdir(parents=True, exist_ok=True)
        self._event_file = monitor_dir / f"{task_id}_events.jsonl"
        self._task_id = task_id

    def emit(self, event: FractalEvent) -> None:
        """Emit an event to the collector."""
        if event.task_id is None and self._task_id:
            # 不知道所属任务的事件（如配置生成的兜底）归入本收集器的任务
            event.task_id = self._task_id
        with self._lock:
            self._buffer.append(event)
            needs_flush = len(self._buffer) >= self._buffer_size

        for callback in self._callbacks:
            try:
                callback(event)
            except Exception as exc:
                self.callback_failures += 1
                logger.warning("Event callback failed: %s", exc)

        if needs_flush:
            self._flush_sync()

    def emit_from_agent(
        self,
        event_type: EventType,
        agent: Any,
        **kwargs: Any,
    ) -> None:
        """Convenience method to emit an event from an agent."""
        from fractalclaw.agent import Agent

        if not isinstance(agent, Agent):
            self.emit(
                FractalEvent(
                    event_type=event_type,
                    message=kwargs.get("message", ""),
                    metadata=kwargs.get("metadata", {}),
                )
            )
            return

        parent = agent.get_parent()
        event = FractalEvent(
            event_type=event_type,
            agent_id=agent.id,
            agent_name=agent.name,
            agent_role=agent.config.role.value if agent.config.role else None,
            parent_agent_id=parent.id if parent else None,
            depth=agent.tree.depth,
            state=agent.state.value if agent.state else None,
            **kwargs,
        )
        self.emit(event)

    def _flush_sync(self) -> None:
        """Synchronous flush of buffered events."""
        if not self._event_file:
            return

        with self._lock:
            events = self._buffer[:]
            self._buffer.clear()

        if not events:
            return

        lines = [e.to_jsonl() for e in events]
        notice = None
        if self._unreported_write_failures:
            notice = FractalEvent(
                event_type=EventType.FALLBACK,
                task_id=events[0].task_id,
                message=f"Fallback: {FALLBACK_TRACE_WRITE_FAILED}",
                metadata={
                    "fallback": FALLBACK_TRACE_WRITE_FAILED,
                    "reason": "追踪事件写入失败，这些事件已丢失",
                    "failures": self._unreported_write_failures,
                    "lost_events": self._lost_events,
                },
            ).to_jsonl()
        try:
            with open(self._event_file, "a", encoding="utf-8") as f:
                f.writelines(([notice] if notice else []) + lines)
            self._unreported_write_failures = 0
            self._lost_events = 0
        except Exception as exc:
            self.write_failures += 1
            self._unreported_write_failures += 1
            self._lost_events += len(lines)
            logger.warning("Failed to write %d trace event(s): %s", len(lines), exc)

    async def flush(self) -> None:
        """Async flush of buffered events."""
        self._flush_sync()

    async def start_auto_flush(self) -> None:
        """Start automatic periodic flushing."""
        while not self._shutdown:
            await asyncio.sleep(self._flush_interval)
            await self.flush()

    def stop(self) -> None:
        """Stop the collector and flush remaining events."""
        self._shutdown = True
        self._flush_sync()

    def read_events(self, task_id: Optional[str] = None) -> list[FractalEvent]:
        """Read all events from the event file."""
        if task_id:
            event_file = self.workspace_root / ".monitor" / f"{task_id}_events.jsonl"
        else:
            event_file = self._event_file

        if not event_file or not event_file.exists():
            return []

        events = []
        try:
            with open(event_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                        data["event_type"] = EventType(data["event_type"])
                        # 忽略本版本不认识的字段，较新的事件文件也能读
                        data = {k: v for k, v in data.items() if k in _EVENT_FIELDS}
                        events.append(FractalEvent(**data))
                    except (ValueError, KeyError, TypeError):
                        # 坏行（不是 JSON、不是对象、缺少或不认识 event_type）只跳过这一行
                        continue
        except Exception:
            pass

        return events


# Global event collector instance
_global_collector: Optional[EventCollector] = None
_global_lock = threading.Lock()


def get_event_collector() -> Optional[EventCollector]:
    """Get the global event collector."""
    return _global_collector


def set_event_collector(collector: EventCollector) -> None:
    """Set the global event collector."""
    global _global_collector
    with _global_lock:
        _global_collector = collector


def open_task_trace(workspace_root: Path, task_id: str) -> EventCollector:
    """为任务建立事件收集器并设为全局收集器，返回它。

    在调度器开始执行任务之前发出的事件（如配置生成的兜底）也要写进这个任务的追踪，
    否则会写进上一个任务的文件，或在还没有收集器时丢失。事件文件以追加方式写入，
    调度器随后为同一任务建立的收集器接着写同一个文件。
    """
    collector = EventCollector(workspace_root=Path(workspace_root))
    collector.set_task(task_id)
    set_event_collector(collector)
    return collector


def emit_event(event: FractalEvent) -> None:
    """Emit an event to the global collector."""
    collector = get_event_collector()
    if collector:
        collector.emit(event)


def emit_agent_event(
    event_type: EventType,
    agent: Any,
    **kwargs: Any,
) -> None:
    """Emit an agent event to the global collector."""
    collector = get_event_collector()
    if collector:
        collector.emit_from_agent(event_type, agent, **kwargs)


def emit_fallback(
    code: str,
    reason: str,
    agent: Any = None,
    task_id: Optional[str] = None,
    **details: Any,
) -> None:
    """发出一条兜底事件：兜底点代码、原因和相关细节。兜底行为本身由调用方照旧执行。"""
    metadata = {"fallback": code, "reason": reason, **details}
    message = f"Fallback: {code}"
    if agent is not None:
        emit_agent_event(EventType.FALLBACK, agent, task_id=task_id, message=message, metadata=metadata)
    else:
        emit_event(FractalEvent(event_type=EventType.FALLBACK, task_id=task_id, message=message, metadata=metadata))
