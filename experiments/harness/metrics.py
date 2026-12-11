"""按对照组汇总批量运行的结果：任务数、成功数、成功率、总成本、每次成功的成本、总耗时。"""

from __future__ import annotations

from typing import Any, Iterable

from .runner import TaskRunResult


def summarize_groups(results: Iterable[TaskRunResult]) -> dict[str, dict[str, Any]]:
    summary: dict[str, dict[str, Any]] = {}
    for result in results:
        metrics = summary.setdefault(
            result.group,
            {
                "tasks": 0,
                "successes": 0,
                "success_rate": 0.0,
                "total_cost": 0.0,
                "cost_per_success": None,
                "total_duration": 0.0,
                # 价格未知的模型调用次数：大于 0 时成本偏低，需要补 models.yaml 的价格
                "unknown_cost_calls": 0,
                "total_tokens": 0,
            },
        )
        metrics["tasks"] += 1
        metrics["successes"] += int(result.success)
        metrics["total_cost"] += result.cost
        metrics["total_duration"] += result.duration
        metrics["unknown_cost_calls"] += result.unknown_cost_calls
        metrics["total_tokens"] += result.input_tokens + result.output_tokens
    for metrics in summary.values():
        metrics["success_rate"] = (
            metrics["successes"] / metrics["tasks"] if metrics["tasks"] else 0.0
        )
        metrics["cost_per_success"] = (
            metrics["total_cost"] / metrics["successes"] if metrics["successes"] else None
        )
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
    if any(m["unknown_cost_calls"] for m in summary.values()):
        lines.append("* 含价格未知的模型调用，成本偏低；在 configs/models.yaml 补充 pricing 后重跑")
    return "\n".join(lines)
