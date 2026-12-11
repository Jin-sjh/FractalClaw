"""读取运行的追踪：用量汇总、失败归因链、两次运行的对比。

用法：
    python -m fractalclaw.monitor.trace_cli summary <运行> [--workspace-root DIR]
    python -m fractalclaw.monitor.trace_cli chain <运行> [--workspace-root DIR]
    python -m fractalclaw.monitor.trace_cli diff <运行 A> <运行 B> [--workspace-root DIR]

<运行> 是 task_id 或事件文件路径。
summary：按节点和整棵树输出模型调用次数、输入 token、输出 token、成本和耗时。
chain：失败归因链，从最早失败的叶节点到根节点，每一环给出节点名、终止原因和错误信息。
diff：两次运行的结束状态、模型调用次数、token、成本、耗时及差值（B 减 A）。
修改前产生的事件文件没有 llm_call、node_finished、run_finished 事件，相应的值显示为未知。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional

UNKNOWN = "未知"


def _default_workspace_root() -> Path:
    return Path(__file__).resolve().parents[3] / "workspace"


def resolve_events_path(target: str, workspace_root: Optional[str] = None) -> Path:
    """参数是现存的文件时直接用；否则当作 task_id，在 <workspace_root>/.monitor/ 下找事件文件。"""
    path = Path(target)
    if path.suffix == ".jsonl" or path.exists():
        return path
    root = Path(workspace_root) if workspace_root else _default_workspace_root()
    return root / ".monitor" / f"{target}_events.jsonl"


def load_events(path: Path) -> list[dict[str, Any]]:
    """逐行读取事件；无法解析的行跳过。"""
    events: list[dict[str, Any]] = []
    # 写入中断的文件可能含不完整的多字节字符：替换掉，只跳过那一行
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                events.append(data)
    return events


def _empty_usage() -> dict[str, Any]:
    return {
        "calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cost": 0.0,
        "unknown_cost_calls": 0,
        "duration": 0.0,
        "failed_calls": 0,
    }


def _add(usage: dict[str, Any], meta: dict[str, Any], success: Any) -> None:
    usage["calls"] += 1
    usage["input_tokens"] += int(meta.get("input_tokens") or 0)
    usage["output_tokens"] += int(meta.get("output_tokens") or 0)
    cost = meta.get("cost")
    if cost is None:
        usage["unknown_cost_calls"] += 1
    else:
        usage["cost"] += float(cost)
    usage["duration"] += float(meta.get("duration") or 0.0)
    if success is False:
        usage["failed_calls"] += 1


def summarize(events: list[dict[str, Any]]) -> dict[str, Any]:
    """按节点汇总 llm_call 事件。合计由各节点相加得到。"""
    nodes: dict[str, dict[str, Any]] = {}
    names: dict[str, str] = {}
    parents: dict[str, Optional[str]] = {}
    run_status: Optional[str] = None
    for event in events:
        agent_id = event.get("agent_id")
        if agent_id and event.get("agent_name"):
            names.setdefault(agent_id, event["agent_name"])
        if agent_id and event.get("parent_agent_id"):
            # 节点挂到父节点之前发出的事件没有父节点；取第一个非空值
            parents.setdefault(agent_id, event["parent_agent_id"])
        if event.get("event_type") == "run_finished":
            run_status = (event.get("metadata") or {}).get("run_status")
        if event.get("event_type") != "llm_call":
            continue
        key = agent_id or "unknown"
        usage = nodes.setdefault(key, _empty_usage())
        _add(usage, event.get("metadata") or {}, event.get("success"))

    totals = _empty_usage()
    for usage in nodes.values():
        for field in totals:
            totals[field] += usage[field]
    return {
        "has_usage": bool(nodes),
        "run_status": run_status,
        "nodes": nodes,
        "names": {node_id: names.get(node_id, node_id) for node_id in nodes},
        "parents": {node_id: parents.get(node_id) for node_id in nodes},
        "totals": totals,
    }


def _fmt_cost(usage: dict[str, Any]) -> str:
    if usage["calls"] and usage["unknown_cost_calls"] == usage["calls"]:
        return UNKNOWN
    text = f"{usage['cost']:.4f}"
    if usage["unknown_cost_calls"]:
        text += f"（另有 {usage['unknown_cost_calls']} 次价格未知）"
    return text


def format_summary(summary: dict[str, Any]) -> str:
    if not summary["has_usage"]:
        return "没有模型调用记录（事件文件早于用量记录，或运行未调用模型）：调用次数、token、成本、耗时均为未知。"
    header = f"{'节点':<28}{'调用':>6}{'输入 token':>12}{'输出 token':>12}{'耗时(s)':>10}  成本"
    lines = []
    if summary.get("run_status"):
        lines.append(f"结束状态：{summary['run_status']}")
    lines.append(header)
    rows = list(summary["nodes"].items()) + [("合计", summary["totals"])]
    for node_id, usage in rows:
        label = (
            "合计"
            if node_id == "合计" and usage is summary["totals"]
            else summary["names"].get(node_id, node_id)
        )
        lines.append(
            f"{label[:27]:<28}{usage['calls']:>6}{usage['input_tokens']:>12}"
            f"{usage['output_tokens']:>12}{usage['duration']:>10.2f}  {_fmt_cost(usage)}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------- 失败归因链

TERMINATION_LABELS = {
    "answered": "模型给出答案",
    "max_iterations": "达到迭代上限",
    "tool_error_limit": "调用错误次数用尽",
    "idle": "空转",
    "cancelled": "已取消",
    "budget_exceeded": "超出预算",
}


def _node_records(events: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    """每个节点最后一条 node_finished 事件，以及它在文件中的位置（时间戳相同时用来排序）。"""
    records: dict[str, dict[str, Any]] = {}
    order: dict[str, int] = {}
    for index, event in enumerate(events):
        if event.get("event_type") != "node_finished" or not event.get("agent_id"):
            continue
        records[event["agent_id"]] = event
        order[event["agent_id"]] = index
    return records, order


def failure_chain(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """从最早失败的叶节点到根节点的链路；没有失败的节点时返回空列表。

    叶节点指自身失败、且没有失败子节点的节点。链路沿 parent_agent_id 向上，
    祖先没有结束记录时仍列出，终止原因和错误为空。
    """
    records, order = _node_records(events)
    names: dict[str, str] = {}
    parents: dict[str, Optional[str]] = {}
    for event in events:
        agent_id = event.get("agent_id")
        if not agent_id:
            continue
        if event.get("agent_name"):
            names.setdefault(agent_id, event["agent_name"])
        if event.get("parent_agent_id"):
            parents.setdefault(agent_id, event["parent_agent_id"])

    failed = {node_id for node_id, record in records.items() if record.get("success") is False}
    if not failed:
        return []
    failed_parents = {parents.get(node_id) for node_id in failed}
    leaves = [node_id for node_id in failed if node_id not in failed_parents] or list(failed)
    start = min(leaves, key=lambda n: (str(records[n].get("timestamp") or ""), order[n]))

    chain: list[dict[str, Any]] = []
    seen: set[str] = set()
    node_id: Optional[str] = start
    while node_id and node_id not in seen:
        seen.add(node_id)
        record = records.get(node_id) or {}
        meta = record.get("metadata") or {}
        chain.append(
            {
                "agent_id": node_id,
                "name": names.get(node_id, node_id),
                "success": record.get("success"),
                "run_status": meta.get("run_status"),
                "termination_reason": meta.get("termination_reason"),
                "error": meta.get("error"),
            }
        )
        node_id = parents.get(node_id)
    return chain


def format_chain(chain: list[dict[str, Any]], run_status: Optional[str] = None) -> str:
    if not chain:
        if run_status and run_status != "completed":
            return f"结束状态：{run_status}；没有失败节点的结束记录（事件文件早于节点结束事件，或失败发生在节点之外）。"
        return "运行没有失败的节点。"
    lines = [f"结束状态：{run_status or UNKNOWN}", "失败归因链（叶节点 → 根节点）："]
    for depth, link in enumerate(chain):
        reason = link["termination_reason"]
        if reason is None:
            reason_text = "未记录（多为子节点失败导致）" if link["success"] is False else "未记录"
        else:
            reason_text = TERMINATION_LABELS.get(reason, reason)
        status = {False: "失败", True: "成功"}.get(link["success"], UNKNOWN)
        indent = "  " * depth
        lines.append(
            f"{indent}{'└─ ' if depth else ''}{link['name']}  [{status}]  终止原因：{reason_text}"
        )
        if link["error"]:
            lines.append(f"{indent}{'   ' if depth else ''}  错误：{str(link['error'])[:300]}")
    return "\n".join(lines)


# ---------------------------------------------------------------- 两次运行的对比

DIFF_FIELDS = ("calls", "input_tokens", "output_tokens", "cost", "elapsed")
_USAGE_FIELDS = ("calls", "input_tokens", "output_tokens", "cost")


def run_metrics(events: list[dict[str, Any]]) -> dict[str, Any]:
    """一次运行的结束状态和用量。优先取 run_finished 的合计；没有时由 llm_call 汇总；都没有时为未知（None）。"""
    finished: dict[str, Any] = {}
    for event in events:
        if event.get("event_type") == "run_finished":
            finished = event.get("metadata") or {}
    metrics: dict[str, Any] = {
        "run_status": finished.get("run_status"),
        **{f: None for f in DIFF_FIELDS},
    }
    totals = finished.get("totals")
    if not totals:
        summary = summarize(events)
        totals = summary["totals"] if summary["has_usage"] else None
    if totals:
        for f in _USAGE_FIELDS:
            metrics[f] = totals.get(f)
        # 有价格未知的调用时，成本合计只是下限，对比时按未知处理，不当作 0 或完整值
        if totals.get("unknown_cost_calls"):
            metrics["cost"] = None
    if finished.get("elapsed") is not None:
        metrics["elapsed"] = finished["elapsed"]
    return metrics


def diff_runs(events_a: list[dict[str, Any]], events_b: list[dict[str, Any]]) -> dict[str, Any]:
    a, b = run_metrics(events_a), run_metrics(events_b)
    delta = {
        f: (b[f] - a[f] if a[f] is not None and b[f] is not None else None) for f in DIFF_FIELDS
    }
    return {"a": a, "b": b, "delta": delta}


def _fmt_value(field: str, value: Any, signed: bool = False) -> str:
    if value is None:
        return UNKNOWN
    if field == "cost":
        return f"{value:+.4f}" if signed else f"{value:.4f}"
    if field == "elapsed":
        return f"{value:+.2f}" if signed else f"{value:.2f}"
    return f"{int(value):+d}" if signed else str(int(value))


def format_diff(diff: dict[str, Any], label_a: str = "A", label_b: str = "B") -> str:
    titles = {
        "calls": "模型调用",
        "input_tokens": "输入 token",
        "output_tokens": "输出 token",
        "cost": "成本",
        "elapsed": "耗时(s)",
    }
    w = max(16, len(label_a) + 2, len(label_b) + 2)
    lines = [
        f"{'':<12}{label_a:>{w}}{label_b:>{w}}{'差值(B-A)':>{w}}",
        f"{'结束状态':<12}{str(diff['a']['run_status'] or UNKNOWN):>{w}}{str(diff['b']['run_status'] or UNKNOWN):>{w}}",
    ]
    for f in DIFF_FIELDS:
        lines.append(
            f"{titles[f]:<12}{_fmt_value(f, diff['a'][f]):>{w}}{_fmt_value(f, diff['b'][f]):>{w}}"
            f"{_fmt_value(f, diff['delta'][f], signed=True):>{w}}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------- 命令行


def _load(target: str, workspace_root: Optional[str]) -> Optional[list[dict[str, Any]]]:
    path = resolve_events_path(target, workspace_root)
    if not path.exists():
        print(f"找不到事件文件：{path}", file=sys.stderr)
        return None
    return load_events(path)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fractalclaw.monitor.trace_cli")
    sub = parser.add_subparsers(dest="command", required=True)
    root_help = "工作区根目录，默认为仓库下的 workspace/"
    summary_parser = sub.add_parser("summary", help="按节点和合计汇总一次运行的模型用量")
    summary_parser.add_argument("target", help="task_id 或事件文件路径")
    summary_parser.add_argument("--workspace-root", default=None, help=root_help)
    chain_parser = sub.add_parser("chain", help="失败归因链：从最早失败的叶节点到根节点")
    chain_parser.add_argument("target", help="task_id 或事件文件路径")
    chain_parser.add_argument("--workspace-root", default=None, help=root_help)
    diff_parser = sub.add_parser("diff", help="对比两次运行的结束状态和用量")
    diff_parser.add_argument("target_a", help="运行 A 的 task_id 或事件文件路径")
    diff_parser.add_argument("target_b", help="运行 B 的 task_id 或事件文件路径")
    diff_parser.add_argument("--workspace-root", default=None, help=root_help)
    args = parser.parse_args(argv)

    if args.command == "diff":
        events_a = _load(args.target_a, args.workspace_root)
        events_b = _load(args.target_b, args.workspace_root)
        if events_a is None or events_b is None:
            return 1
        label_a, label_b = Path(args.target_a).stem, Path(args.target_b).stem
        print(format_diff(diff_runs(events_a, events_b), label_a, label_b))
        return 0

    events = _load(args.target, args.workspace_root)
    if events is None:
        return 1
    if args.command == "chain":
        print(format_chain(failure_chain(events), run_metrics(events)["run_status"]))
    else:
        print(format_summary(summarize(events)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
