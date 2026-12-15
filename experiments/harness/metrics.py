"""按对照组汇总批量运行的结果：任务数、成功数、成功率、总成本、每次成功的成本、总耗时。

使用 v2 路径的运行另有一组指标（从事件文件收集，见 `collect_v2_stats`）：小模型承担的 token
占比（升级、接手时的强模型调用不计入）、升级触发率、接手率、通用执行者使用率、计划校验失败率、
违规数。没有这些数据的组显示为空缺（None、表中为“-”），不是 0。
"""

from __future__ import annotations

import statistics
from typing import Any, Iterable, Optional

from .runner import TaskRunResult

V2_KEYS = (
    "v2_small_token_share",
    "v2_escalation_rate",
    "v2_takeover_rate",
    "v2_generic_rate",
    "v2_plan_failure_rate",
    "v2_violations",
)


def collect_run_class(events: Iterable[dict[str, Any]]) -> Optional[str]:
    """运行的分类：用到暂存 agent 为 "staged"，否则用到转正类型为 "promoted"，都没有为 None。

    分类决定统计行：staged 或 promoted 的运行单独成行（如 "A/staged"），不与普通行合并。
    旧事件没有 source 字段，视为生成的 agent。
    """
    classes: set[str] = set()
    for event in events:
        if event.get("event_type") != "agent_spawned":
            continue
        source = str((event.get("metadata") or {}).get("source") or "generated")
        classes.add(source)
    if "staged" in classes:
        return "staged"
    if "promoted" in classes:
        return "promoted"
    return None


def row_name(group: str, run_class: Optional[str]) -> str:
    return group if not run_class else f"{group}/{run_class}"


def collect_v2_stats(events: Iterable[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """一次运行的 v2 计数。没有计划校验事件（不是 v2 运行）时返回 None。"""
    small_tokens = total_tokens = generic_used = violations = 0
    verified: set[str] = set()
    escalated: set[str] = set()
    takeover: set[str] = set()
    plan_events = 0
    plan_invalid_first = False
    for event in events:
        kind = event.get("event_type")
        meta = event.get("metadata") or {}
        if kind == "llm_call":
            tokens = int(meta.get("input_tokens") or 0) + int(meta.get("output_tokens") or 0)
            total_tokens += tokens
            if meta.get("harness_tier") == "small":
                small_tokens += tokens
        elif kind == "plan_validated":
            plan_events += 1
            if meta.get("attempt") == 1 and event.get("success") is False:
                plan_invalid_first = True
        elif kind == "task_verified":
            verified.add(str(meta.get("subtask")))
        elif kind == "repair_escalated":
            target = escalated if meta.get("to_level") == "escalate" else takeover
            target.add(str(meta.get("subtask")))
        elif kind == "generic_executor_used":
            generic_used += 1
        elif kind == "protocol_violation":
            violations += 1
    if not plan_events:
        return None
    return {
        "small_tokens": small_tokens,
        "total_tokens": total_tokens,
        "subtasks": len(verified),
        "escalated": len(escalated),
        "takeover": len(takeover),
        "generic_used": generic_used,
        "plan_invalid_first": plan_invalid_first,
        "violations": violations,
    }


def _ratio(numerator: float, denominator: float) -> Optional[float]:
    return numerator / denominator if denominator else None


def _v2_metrics(stats_list: list[dict[str, Any]]) -> dict[str, Any]:
    if not stats_list:
        return dict.fromkeys(V2_KEYS)

    def total(key: str) -> int:
        return sum(int(s[key]) for s in stats_list)

    subtasks = total("subtasks")
    return {
        "v2_small_token_share": _ratio(total("small_tokens"), total("total_tokens")),
        "v2_escalation_rate": _ratio(total("escalated"), subtasks),
        "v2_takeover_rate": _ratio(total("takeover"), subtasks),
        "v2_generic_rate": _ratio(total("generic_used"), subtasks),
        "v2_plan_failure_rate": _ratio(total("plan_invalid_first"), len(stats_list)),
        "v2_violations": total("violations"),
    }


def summarize_groups(results: Iterable[TaskRunResult]) -> dict[str, dict[str, Any]]:
    summary: dict[str, dict[str, Any]] = {}
    v2_stats: dict[str, list[dict[str, Any]]] = {}
    success_costs: dict[str, list[float]] = {}
    for result in results:
        name = row_name(result.group, getattr(result, "run_class", None))
        if result.v2:
            v2_stats.setdefault(name, []).append(result.v2)
        metrics = summary.setdefault(
            name,
            {
                "tasks": 0,
                "successes": 0,
                "success_rate": 0.0,
                "total_cost": 0.0,
                "cost_per_success": None,
                # 每次成功的成本的中位数（门槛判断用，对离群运行稳健）
                "median_cost_per_success": None,
                "total_duration": 0.0,
                # 价格未知的模型调用次数：大于 0 时成本偏低，需要补 models.yaml 的价格
                "unknown_cost_calls": 0,
                # 因操作系统层面的失败（I-010）作废的运行数：大于 0 时这一组不可用于门槛判断
                "environment_errors": 0,
                "total_tokens": 0,
            },
        )
        if result.success:
            success_costs.setdefault(name, []).append(result.cost)
        metrics["tasks"] += 1
        metrics["successes"] += int(result.success)
        metrics["total_cost"] += result.cost
        metrics["total_duration"] += result.duration
        metrics["unknown_cost_calls"] += result.unknown_cost_calls
        metrics["environment_errors"] += int(bool(getattr(result, "environment_error", False)))
        metrics["total_tokens"] += result.input_tokens + result.output_tokens
    for metrics in summary.values():
        metrics["success_rate"] = (
            metrics["successes"] / metrics["tasks"] if metrics["tasks"] else 0.0
        )
        metrics["cost_per_success"] = (
            metrics["total_cost"] / metrics["successes"] if metrics["successes"] else None
        )
    for name, metrics in summary.items():
        costs = success_costs.get(name)
        metrics["median_cost_per_success"] = statistics.median(costs) if costs else None
        metrics.update(_v2_metrics(v2_stats.get(name, [])))
    return summary


def format_table(summary: dict[str, dict[str, Any]]) -> str:
    header = f"{'组':<6}{'任务':>6}{'成功':>6}{'成功率':>9}{'总成本':>12}{'每次成功成本':>14}{'总耗时(s)':>12}{'token':>12}"
    lines = [header]
    for name, m in summary.items():
        mark = "*" if m["unknown_cost_calls"] else ""
        per_success = (
            f"{m['cost_per_success']:.4f}{mark}" if m["cost_per_success"] is not None else "-"
        )
        cost = f"{m['total_cost']:.4f}{mark}"
        lines.append(
            f"{name:<6}{m['tasks']:>6}{m['successes']:>6}{m['success_rate']:>9.1%}{cost:>12}"
            f"{per_success:>14}{m['total_duration']:>12.1f}{m['total_tokens']:>12}"
        )
    if any(m.get("environment_errors") for m in summary.values()):
        lines.append("! 有运行因环境错误作废（如 0xC0000142），相应的组不能用于门槛判断")
    if any(m["unknown_cost_calls"] for m in summary.values()):
        lines.append("* 含价格未知的模型调用，成本偏低；在 configs/models.yaml 补充 pricing 后重跑")
    if any(m.get("v2_small_token_share") is not None for m in summary.values()):
        lines.extend(_format_v2_table(summary))
    return "\n".join(lines)


def _pct(value: Optional[float]) -> str:
    return f"{value:.1%}" if value is not None else "-"


def _format_v2_table(summary: dict[str, dict[str, Any]]) -> list[str]:
    header = (
        f"\n{'v2 指标':<8}{'小模型token':>12}{'升级率':>9}{'接手率':>9}"
        f"{'通用使用率':>12}{'计划失败率':>12}{'违规':>6}"
    )
    lines = [header]
    for name, m in summary.items():
        violations = m.get("v2_violations")
        violations_text = "-" if violations is None else str(violations)
        lines.append(
            f"{name:<8}{_pct(m.get('v2_small_token_share')):>12}"
            f"{_pct(m.get('v2_escalation_rate')):>9}{_pct(m.get('v2_takeover_rate')):>9}"
            f"{_pct(m.get('v2_generic_rate')):>12}{_pct(m.get('v2_plan_failure_rate')):>12}"
            f"{violations_text:>6}"
        )
    return lines
