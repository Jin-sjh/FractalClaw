"""任务集：YAML 定义的任务，每个任务带确定性的验收条件，并标明属于开发集还是留出集。

格式：

    name: baseline
    tasks:
      - id: hello
        split: dev            # dev 或 holdout
        category: project     # 可选
        task: 任务文本
        checks:
          - file: hello.py            # 文件存在
            pattern: "def hello"      # 可选：内容匹配该正则
          - command: python -m pytest -q   # 在产物目录中运行，退出码为 0
            timeout: 120                    # 可选，秒
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

SPLITS = ("dev", "holdout")
DEFAULT_COMMAND_TIMEOUT = 120.0


class TaskSetError(ValueError):
    """任务集格式错误。信息中包含出错任务的标识。"""


@dataclass
class Check:
    kind: str  # "file" 或 "command"
    path: Optional[str] = None
    pattern: Optional[str] = None
    command: Optional[str] = None
    timeout: float = DEFAULT_COMMAND_TIMEOUT

    def describe(self) -> str:
        if self.kind == "file":
            return f"file {self.path}" + (f" ~ /{self.pattern}/" if self.pattern else "")
        return f"command {self.command}"


@dataclass
class ExperimentTask:
    id: str
    text: str
    checks: list[Check]
    split: str
    category: Optional[str] = None


@dataclass
class TaskSet:
    name: str
    tasks: list[ExperimentTask]
    source: Optional[str] = None

    def select(self, split: Optional[str] = None) -> list[ExperimentTask]:
        if split is None:
            return list(self.tasks)
        return [t for t in self.tasks if t.split == split]

    def get(self, task_id: str) -> ExperimentTask:
        for task in self.tasks:
            if task.id == task_id:
                return task
        raise KeyError(task_id)


@dataclass
class EvaluationResult:
    passed: bool
    checks: list[dict[str, Any]] = field(default_factory=list)


def _parse_check(raw: Any, label: str, index: int) -> Check:
    where = f"任务 {label} 的第 {index + 1} 条验收条件"
    if not isinstance(raw, dict):
        raise TaskSetError(f"{where}不是映射")
    if "file" in raw and "command" in raw:
        raise TaskSetError(f"{where}同时写了 file 和 command")
    if "file" in raw:
        path = raw["file"]
        if not isinstance(path, str) or not path.strip():
            raise TaskSetError(f"{where}的 file 为空")
        pattern = raw.get("pattern")
        if pattern is not None:
            try:
                re.compile(str(pattern))
            except re.error as exc:
                raise TaskSetError(f"{where}的 pattern 不是合法的正则：{exc}") from exc
            pattern = str(pattern)
        return Check(kind="file", path=path, pattern=pattern)
    if "command" in raw:
        command = raw["command"]
        if not isinstance(command, str) or not command.strip():
            raise TaskSetError(f"{where}的 command 为空")
        timeout = float(raw.get("timeout", DEFAULT_COMMAND_TIMEOUT))
        return Check(kind="command", command=command, timeout=timeout)
    raise TaskSetError(f"{where}既没有 file 也没有 command")


def _parse_task(raw: Any, position: int, seen: set[str]) -> ExperimentTask:
    if not isinstance(raw, dict):
        raise TaskSetError(f"任务 #{position} 不是映射")
    task_id = raw.get("id")
    if not isinstance(task_id, str) or not task_id.strip():
        raise TaskSetError(f"任务 #{position} 缺少 id")
    if task_id in seen:
        raise TaskSetError(f"任务 {task_id} 的 id 重复")
    seen.add(task_id)
    text = raw.get("task")
    if not isinstance(text, str) or not text.strip():
        raise TaskSetError(f"任务 {task_id} 缺少任务文本（task）")
    split = raw.get("split")
    if split not in SPLITS:
        raise TaskSetError(
            f"任务 {task_id} 的 split 必须是 {' 或 '.join(SPLITS)}，实际为 {split!r}"
        )
    checks_raw = raw.get("checks")
    if not checks_raw:
        raise TaskSetError(f"任务 {task_id} 没有验收条件（checks）")
    if not isinstance(checks_raw, list):
        raise TaskSetError(f"任务 {task_id} 的 checks 必须是列表")
    checks = [_parse_check(c, task_id, i) for i, c in enumerate(checks_raw)]
    category = raw.get("category")
    return ExperimentTask(
        id=task_id, text=text.strip(), checks=checks, split=split, category=category
    )


def load_taskset(path: str | Path) -> TaskSet:
    """加载并校验任务集。任何一个任务格式错误都在运行前报错。"""
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise TaskSetError(f"任务集 {path} 不是合法的 YAML：{exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list) or not data["tasks"]:
        raise TaskSetError(f"任务集 {path} 缺少非空的 tasks 列表")
    seen: set[str] = set()
    tasks = [_parse_task(raw, i + 1, seen) for i, raw in enumerate(data["tasks"])]
    return TaskSet(name=str(data.get("name") or path.stem), tasks=tasks, source=str(path))


def _evaluate_check(check: Check, workdir: Path) -> dict[str, Any]:
    if check.kind == "file":
        target = workdir / check.path
        if not target.is_file():
            return {
                "check": check.describe(),
                "passed": False,
                "detail": f"文件不存在：{check.path}",
            }
        if check.pattern is None:
            return {"check": check.describe(), "passed": True, "detail": "文件存在"}
        content = target.read_text(encoding="utf-8", errors="replace")
        if re.search(check.pattern, content, re.MULTILINE):
            return {"check": check.describe(), "passed": True, "detail": "内容匹配"}
        return {
            "check": check.describe(),
            "passed": False,
            "detail": f"内容不匹配 /{check.pattern}/",
        }

    try:
        completed = subprocess.run(
            check.command,
            shell=True,
            cwd=workdir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=check.timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "check": check.describe(),
            "passed": False,
            "detail": f"超时（{check.timeout:g} 秒）",
        }
    output = (completed.stdout + completed.stderr)[-500:]
    return {
        "check": check.describe(),
        "passed": completed.returncode == 0,
        "detail": f"退出码 {completed.returncode}",
        "output_tail": output,
    }


def evaluate_task(task: ExperimentTask, workdir: str | Path) -> EvaluationResult:
    """按任务的全部验收条件检查产物目录。全部通过才算成功。"""
    workdir = Path(workdir)
    if not workdir.is_dir():
        return EvaluationResult(
            passed=False,
            checks=[{"check": "workdir", "passed": False, "detail": f"产物目录不存在：{workdir}"}],
        )
    results = [_evaluate_check(check, workdir) for check in task.checks]
    return EvaluationResult(passed=all(r["passed"] for r in results), checks=results)
