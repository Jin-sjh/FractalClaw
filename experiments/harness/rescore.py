"""对已保存的运行结果按当前任务集重新评分（不调用模型，不改动原结果文件）。

用于任务集的验收条件修正之后：工作区里的产物不变，只按修正后的验收条件重新判定成功，
再重算指标和门槛。结果写到新文件，并注明来源。

用法：
    python -m experiments.harness.rescore --results <原结果.json> \
        --tasks <任务集.yaml> --output <新文件.json>
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import json
from pathlib import Path
from typing import Any, Optional

from .gates import evaluate_present
from .metrics import summarize_groups
from .runner import STOPPED_STATUSES, TaskRunResult, _environment_in_events
from .taskset import evaluate_task, load_taskset

_FIELDS = {f.name for f in dataclasses.fields(TaskRunResult)}


def rescore(source: dict[str, Any], tasks_file: Path) -> dict[str, Any]:
    """返回重新评分后的结果字典，source 不会被修改。"""
    tasks = {t.id: t for t in load_taskset(tasks_file).tasks}
    results: list[dict[str, Any]] = []
    for original in source.get("results", []):
        task = tasks.get(original["task_id"])
        if task is None:
            raise KeyError(f"任务集里没有 {original['task_id']!r}，无法重新评分")
        evaluation = evaluate_task(task, original["workspace"])
        env = evaluation.environment_error or _environment_in_events(Path(original["events_file"]))
        success = (
            evaluation.passed
            and original.get("error") is None
            and original.get("run_status") not in STOPPED_STATUSES
            and not env
        )
        updated = copy.deepcopy(original)
        updated["success"] = success
        updated["checks"] = evaluation.checks
        updated["environment_error"] = env
        results.append(updated)

    objects = [TaskRunResult(**{k: v for k, v in r.items() if k in _FIELDS}) for r in results]
    metrics = summarize_groups(objects)
    gates = evaluate_present(metrics)
    out = copy.deepcopy(source)
    out["results"] = results
    out["metrics"] = metrics
    out["gates"] = [{"name": g.name, "verdict": g.verdict, "detail": g.detail} for g in gates]
    return out


def changed_outcomes(
    source: dict[str, Any], rescored: dict[str, Any]
) -> list[tuple[str, str, bool, bool]]:
    """成功与否发生变化的运行：(组, 任务, 原来, 现在)。"""
    before = {(r["group"], r["task_id"]): r for r in source.get("results", [])}
    changed = []
    for r in rescored["results"]:
        old = before[(r["group"], r["task_id"])]["success"]
        if old != r["success"]:
            changed.append((r["group"], r["task_id"], old, r["success"]))
    return changed


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m experiments.harness.rescore")
    parser.add_argument("--results", required=True, help="原结果文件（不会被修改）")
    parser.add_argument("--tasks", required=True, help="修正后的任务集 YAML")
    parser.add_argument("--output", required=True, help="新结果文件的路径")
    args = parser.parse_args(argv)

    source_path = Path(args.results)
    source = json.loads(source_path.read_text(encoding="utf-8"))
    rescored = rescore(source, Path(args.tasks))
    rescored["rescored_from"] = str(source_path)
    rescored["rescored_tasks"] = str(args.tasks)
    text = json.dumps(rescored, ensure_ascii=False, indent=2)
    Path(args.output).write_text(text, encoding="utf-8")
    for group, task_id, old, new in changed_outcomes(source, rescored):
        print(f"{group:<4} {task_id:<18} {old} -> {new}")
    for name, m in rescored["metrics"].items():
        print(f"{name}: {m['successes']}/{m['tasks']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
