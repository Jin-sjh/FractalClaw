"""一次运行共享的上下文：取消令牌、资源账本、模型价格表。

整棵 Agent 树共用同一个 RunContext。检查点调用 ``check()``：
超出硬上限时抛出 ``BudgetExceeded``，已取消时抛出 ``RunCancelled``。
本模块只依赖标准库，位于依赖方向的最底层。
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable, Optional


class RunStopped(Exception):
    """运行被要求停止（取消或超出预算）的基类。"""


class RunCancelled(RunStopped):
    """运行已被取消。"""

    def __init__(self, reason: str = "cancelled"):
        self.reason = reason
        super().__init__(f"运行已取消：{reason}")


class BudgetExceeded(RunStopped):
    """运行超出了硬上限。item 为 tokens、cost 或 seconds。"""

    def __init__(self, item: str, used: float, limit: float):
        self.item = item
        self.used = used
        self.limit = limit
        super().__init__(f"超出预算：{item} 已用 {used:g}，上限 {limit:g}")


@dataclass
class BudgetLimits:
    """硬上限。None 表示不设。"""

    max_tokens: Optional[int] = None
    max_cost: Optional[float] = None
    max_seconds: Optional[float] = None

    def is_set(self) -> bool:
        return any(v is not None for v in (self.max_tokens, self.max_cost, self.max_seconds))

    def to_dict(self) -> dict[str, Optional[float]]:
        return {
            "max_tokens": self.max_tokens,
            "max_cost": self.max_cost,
            "max_seconds": self.max_seconds,
        }


@dataclass
class Usage:
    """一个节点或整棵树的累计用量。成本未知的调用单独计数，不当作 0。"""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    unknown_cost_calls: int = 0
    duration: float = 0.0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def add(
        self,
        input_tokens: int,
        output_tokens: int,
        cost: Optional[float],
        duration: float,
    ) -> None:
        self.calls += 1
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        if cost is None:
            self.unknown_cost_calls += 1
        else:
            self.cost += cost
        self.duration += duration

    def to_dict(self) -> dict[str, float]:
        return {
            "calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "cost": self.cost,
            "unknown_cost_calls": self.unknown_cost_calls,
            "duration": self.duration,
        }


class ResourceLedger:
    """整棵树共享的资源账本：按节点累计，并给出合计。"""

    def __init__(
        self,
        limits: Optional[BudgetLimits] = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.limits = limits or BudgetLimits()
        self._clock = clock
        self._started = clock()
        self._nodes: dict[str, Usage] = {}
        self._total = Usage()

    def record(
        self,
        node_id: str,
        input_tokens: int,
        output_tokens: int,
        cost: Optional[float],
        duration: float,
    ) -> None:
        self._nodes.setdefault(node_id, Usage()).add(input_tokens, output_tokens, cost, duration)
        self._total.add(input_tokens, output_tokens, cost, duration)

    def node(self, node_id: str) -> Usage:
        return self._nodes.get(node_id, Usage())

    def nodes(self) -> dict[str, Usage]:
        return dict(self._nodes)

    def totals(self) -> Usage:
        return self._total

    def elapsed(self) -> float:
        return self._clock() - self._started

    def exceeded(self) -> Optional[BudgetExceeded]:
        """返回超出的那一项；没有超出时返回 None。"""
        limits = self.limits
        if limits.max_tokens is not None and self._total.total_tokens > limits.max_tokens:
            return BudgetExceeded("tokens", self._total.total_tokens, limits.max_tokens)
        if limits.max_cost is not None and self._total.cost > limits.max_cost:
            return BudgetExceeded("cost", self._total.cost, limits.max_cost)
        if limits.max_seconds is not None:
            elapsed = self.elapsed()
            if elapsed > limits.max_seconds:
                return BudgetExceeded("seconds", elapsed, limits.max_seconds)
        return None

    def check(self) -> None:
        error = self.exceeded()
        if error is not None:
            raise error


class CancelToken:
    """沿 Agent 树共享的取消令牌。"""

    def __init__(self) -> None:
        self._cancelled = False
        self.reason: Optional[str] = None
        self._event: Optional[asyncio.Event] = None

    def cancel(self, reason: str = "cancelled") -> None:
        if not self._cancelled:
            self._cancelled = True
            self.reason = reason
        if self._event is not None:
            self._event.set()

    def is_cancelled(self) -> bool:
        return self._cancelled

    def check(self) -> None:
        if self._cancelled:
            raise RunCancelled(self.reason or "cancelled")

    async def wait(self) -> None:
        """等到被取消为止。"""
        if self._event is None:
            self._event = asyncio.Event()
            if self._cancelled:
                self._event.set()
        await self._event.wait()


@dataclass
class RunContext:
    """一次运行的共享状态。"""

    run_id: str = field(default_factory=lambda: f"run_{uuid.uuid4().hex[:12]}")
    limits: BudgetLimits = field(default_factory=BudgetLimits)
    prices: dict[str, tuple[float, float]] = field(default_factory=dict)
    cancel_token: CancelToken = field(default_factory=CancelToken)
    # 追踪目录（<workspace_root>/.monitor/<task_id>）；为空时不写内容存储和配置快照
    trace_dir: Optional[str] = None
    store_content: bool = True
    # 追踪写入失败的次数（内容存储等）；大于 0 时结果标明追踪不完整
    trace_failures: int = 0
    ledger: ResourceLedger = field(init=False)
    stop_error: Optional[BudgetExceeded] = field(default=None, init=False)
    _seen: set[str] = field(default_factory=set, init=False, repr=False)

    def __post_init__(self) -> None:
        self.ledger = ResourceLedger(self.limits)

    def check(self) -> None:
        """检查点：超出预算优先于取消。

        超出预算时同时触发取消令牌，使正在运行的子进程也停止。
        """
        if self.stop_error is None:
            self.stop_error = self.ledger.exceeded()
        if self.stop_error is not None:
            self.cancel_token.cancel("budget_exceeded")
            raise self.stop_error
        self.cancel_token.check()

    def cost_for(self, model: str, input_tokens: int, output_tokens: int) -> Optional[float]:
        """按价格表（每千 token）计算成本；模型没有价格时返回 None。"""
        price = self.prices.get(model)
        if price is None:
            return None
        return input_tokens / 1000 * price[0] + output_tokens / 1000 * price[1]

    def first_time(self, key: str) -> bool:
        """同一运行中同一个 key 只在第一次返回 True。"""
        if key in self._seen:
            return False
        self._seen.add(key)
        return True
