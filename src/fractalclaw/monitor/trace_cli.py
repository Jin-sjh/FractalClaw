"""读取一次运行的追踪，汇总用量。

用法：
    python -m fractalclaw.monitor.trace_cli summary <task_id 或事件文件路径> [--workspace-root DIR]

按节点和整棵树输出模型调用次数、输入 token、输出 token、成本和耗时。
修改前产生的事件文件没有 llm_call 事件，用量显示为未知。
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
    with open(path, "r", encoding="utf-8") as f:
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
        if agent_id and "parent_agent_id" in event:
            parents.setdefault(agent_id, event.get("parent_agent_id"))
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
        label = "合计" if node_id == "合计" and usage is summary["totals"] else summary["names"].get(node_id, node_id)
        lines.append(
            f"{label[:27]:<28}{usage['calls']:>6}{usage['input_tokens']:>12}"
            f"{usage['output_tokens']:>12}{usage['duration']:>10.2f}  {_fmt_cost(usage)}"
        )
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fractalclaw.monitor.trace_cli")
    sub = parser.add_subparsers(dest="command", required=True)
    summary_parser = sub.add_parser("summary", help="按节点和合计汇总一次运行的模型用量")
    summary_parser.add_argument("target", help="task_id 或事件文件路径")
    summary_parser.add_argument("--workspace-root", default=None, help="工作区根目录，默认为仓库下的 workspace/")
    args = parser.parse_args(argv)

    path = resolve_events_path(args.target, args.workspace_root)
    if not path.exists():
        print(f"找不到事件文件：{path}", file=sys.stderr)
        return 1
    print(format_summary(summarize(load_events(path))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
