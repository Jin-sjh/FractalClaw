"""CP2 / CP3 门槛判断。阈值取自用户已确认的记录（见 .viberigor/state/workflow-state.md，S8-1）。

每个门返回 `pass`、`fail`、`soft-flag`（软门，只差一次运行的噪声）或 `insufficient`（样本不足，
不判断通过或不通过）。输入是 `summarize_groups` 的汇总结果。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

# CP2
GENERIC_RATE_MAX = 0.25  # 通用执行者使用率上限（组内汇总）
PLAN_FAILURE_RATE_MAX = 0.25  # 计划首次校验失败率上限（组内汇总）
# CP3
SUCCESS_TOLERANCE = 0.10  # C2 成功率可比 A 低的最大差距（10 个百分点）
COST_RATIO_MAX = 0.60  # C2 每次成功的中位成本 ≤ A 的 60%
MIN_RUNS = 20  # 每组最少运行次数（CP2、CP3 通用）
MIN_SUCCESSES_FOR_COST = 5  # 计算成本门所需的每组最少成功数

PASS = "pass"
FAIL = "fail"
SOFT_FLAG = "soft-flag"
INSUFFICIENT = "insufficient"


@dataclass(frozen=True)
class GateResult:
    name: str
    verdict: str
    detail: str


def _insufficient(name: str, reason: str) -> GateResult:
    return GateResult(name, INSUFFICIENT, reason)


def _row(summary: dict[str, dict[str, Any]], group: str) -> Optional[dict[str, Any]]:
    return summary.get(group)


def _environment_blocked(row: dict[str, Any], group: str) -> Optional[str]:
    """组里有环境错误作废的运行时，不能判断门槛（I-010）。返回原因，没有则为 None。"""
    count = row.get("environment_errors") or 0
    if count:
        return f"{group} 组有 {count} 次运行因环境错误作废，结果不可用于门槛判断"
    return None


def check_cp2_rate(
    summary: dict[str, dict[str, Any]], group: str, key: str, limit: float, name: str
) -> GateResult:
    """单项 CP2 门：组内某个 v2 比率不超过上限。"""
    row = _row(summary, group)
    if row is None:
        return _insufficient(name, f"没有 {group} 组")
    blocked = _environment_blocked(row, group)
    if blocked:
        return _insufficient(name, blocked)
    if row["tasks"] < MIN_RUNS:
        return _insufficient(name, f"{group} 组只有 {row['tasks']} 次运行，需要至少 {MIN_RUNS}")
    value = row.get(key)
    if value is None:
        return _insufficient(name, f"{group} 组没有 {key} 数据")
    verdict = PASS if value <= limit + 1e-12 else FAIL
    return GateResult(name, verdict, f"{key}={value:.3f}，上限 {limit}")


def check_cp3_success(
    summary: dict[str, dict[str, Any]], baseline: str = "A", candidate: str = "C2"
) -> GateResult:
    """CP3 成功率门：候选组成功率不低于基线减 10 个百分点。

    差距超过 10 pp 但不超过 10 pp + 1/n（只差一次运行）为 soft-flag；再多为 fail。
    n 取两组中较小的运行次数。
    """
    name = "CP3-success"
    a, c = _row(summary, baseline), _row(summary, candidate)
    if a is None or c is None:
        return _insufficient(name, f"缺少 {baseline} 或 {candidate} 组")
    for group, row in ((baseline, a), (candidate, c)):
        blocked = _environment_blocked(row, group)
        if blocked:
            return _insufficient(name, blocked)
    n = min(a["tasks"], c["tasks"])
    if n < MIN_RUNS:
        return _insufficient(name, f"最少一组只有 {n} 次运行，需要至少 {MIN_RUNS}")
    gap = a["success_rate"] - c["success_rate"]
    detail = (
        f"{baseline}={a['success_rate']:.3f}，{candidate}={c['success_rate']:.3f}，差距={gap:.3f}"
    )
    if gap <= SUCCESS_TOLERANCE + 1e-12:
        return GateResult(name, PASS, detail)
    if gap <= SUCCESS_TOLERANCE + 1.0 / n + 1e-12:
        return GateResult(name, SOFT_FLAG, detail + f"，超出容差不超过一次运行（1/{n}）")
    return GateResult(name, FAIL, detail)


def check_cp3_cost(
    summary: dict[str, dict[str, Any]], baseline: str = "A", candidate: str = "C2"
) -> GateResult:
    """CP3 成本门：候选组每次成功的中位成本不超过基线的 60%。成功数不足 5 时为 insufficient。"""
    name = "CP3-cost"
    a, c = _row(summary, baseline), _row(summary, candidate)
    if a is None or c is None:
        return _insufficient(name, f"缺少 {baseline} 或 {candidate} 组")
    for group, row in ((baseline, a), (candidate, c)):
        blocked = _environment_blocked(row, group)
        if blocked:
            return _insufficient(name, blocked)
    if a["successes"] < MIN_SUCCESSES_FOR_COST or c["successes"] < MIN_SUCCESSES_FOR_COST:
        return _insufficient(
            name,
            f"成功数不足：{baseline}={a['successes']}，{candidate}={c['successes']}，"
            f"需要每组至少 {MIN_SUCCESSES_FOR_COST}",
        )
    base_cost = a["median_cost_per_success"]
    cand_cost = c["median_cost_per_success"]
    if not base_cost or cand_cost is None:
        return _insufficient(name, "中位成本不可用")
    ratio = cand_cost / base_cost
    detail = f"{candidate}/{baseline} 中位成本比={ratio:.3f}，上限 {COST_RATIO_MAX}"
    verdict = PASS if ratio <= COST_RATIO_MAX + 1e-12 else FAIL
    return GateResult(name, verdict, detail)


def evaluate_cp2(summary: dict[str, dict[str, Any]], group: str = "C2") -> list[GateResult]:
    return [
        check_cp2_rate(summary, group, "v2_generic_rate", GENERIC_RATE_MAX, "CP2-generic"),
        check_cp2_rate(
            summary, group, "v2_plan_failure_rate", PLAN_FAILURE_RATE_MAX, "CP2-plan-failure"
        ),
    ]


def evaluate_cp3(summary: dict[str, dict[str, Any]]) -> list[GateResult]:
    return [check_cp3_success(summary), check_cp3_cost(summary)]


def evaluate_present(summary: dict[str, dict[str, Any]]) -> list[GateResult]:
    """只评估汇总里存在的门：有 C2 组才算 CP2，有 A 与 C2 组才算 CP3。其余不出现。"""
    results: list[GateResult] = []
    if "C2" in summary:
        results.extend(evaluate_cp2(summary, "C2"))
    if "A" in summary and "C2" in summary:
        results.extend(evaluate_cp3(summary))
    return results


def format_gates(results: list[GateResult]) -> str:
    if not results:
        return ""
    lines = ["\n门槛判断（CP2 / CP3）："]
    lines.extend(f"  {r.name:<18}{r.verdict:<14}{r.detail}" for r in results)
    return "\n".join(lines)
