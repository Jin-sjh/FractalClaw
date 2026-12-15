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
          - command: python -m pytest -q   # 在产物目录中运行，退出码为 0；不经过 shell，
                                           # 参数按 POSIX 规则拆分，开头的 python 指当前解释器
            timeout: 120                    # 可选，秒
"""

from __future__ import annotations

import os
import re
import shlex
import signal
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

from fractalclaw.common.environment import is_environment_exit
from fractalclaw.common.redact import is_secret_name, redact, secret_values

SPLITS = ("dev", "holdout")
DEFAULT_COMMAND_TIMEOUT = 120.0
OUTPUT_TAIL_CHARS = 500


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

    @property
    def environment_error(self) -> bool:
        """有验收命令以操作系统错误（如 0xC0000142）结束：这次运行不可用于比较（I-010）。"""
        return any(c.get("environment") for c in self.checks)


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
        try:
            timeout = float(raw.get("timeout", DEFAULT_COMMAND_TIMEOUT))
        except (TypeError, ValueError):
            raise TaskSetError(f"{where}的 timeout 不是数字：{raw.get('timeout')!r}") from None
        if timeout <= 0:
            raise TaskSetError(f"{where}的 timeout 必须大于 0")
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
        argv = command_argv(check.command or "")
    except ValueError as exc:
        return {"check": check.describe(), "passed": False, "detail": f"命令无法解析：{exc}"}
    returncode, output = _run_command(argv, workdir, check.timeout)
    if returncode is None:
        return {
            "check": check.describe(),
            "passed": False,
            "detail": f"超时（{check.timeout:g} 秒）",
            "output_tail": output,
        }
    if is_environment_exit(returncode):
        return {
            "check": check.describe(),
            "passed": False,
            "environment": True,
            "detail": f"环境错误：退出码 {returncode:#x}（操作系统层面的失败，不是产物的问题）",
            "output_tail": output,
        }
    return {
        "check": check.describe(),
        "passed": returncode == 0,
        "detail": f"退出码 {returncode}",
        "output_tail": output,
    }


def command_argv(command: str) -> list[str]:
    """把检查命令拆成参数列表。按 POSIX 规则拆分，不经过 shell；开头的 python 换成当前解释器。

    不用 shell 是为了让产物目录里的 python.bat 之类无法顶替解释器，也让超时能结束整棵进程树。
    """
    argv = shlex.split(command, posix=True)
    if not argv:
        raise ValueError("命令为空")
    if argv[0] in ("python", "python3"):
        argv[0] = sys.executable
    return argv


def _check_env() -> dict[str, str]:
    """检查命令的环境：去掉名称像密钥的变量，被测代码拿不到模型凭据。"""
    return {name: value for name, value in os.environ.items() if not is_secret_name(name)}


def _run_command(argv: list[str], workdir: Path, timeout: float) -> tuple[Optional[int], str]:
    """运行检查命令，返回 (退出码, 输出末尾)。超时返回的退出码为 None，并结束整棵进程树。"""
    secrets = secret_values()
    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    try:
        process = subprocess.Popen(
            argv,
            cwd=workdir,
            env=_check_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            **kwargs,
        )
    except OSError as exc:
        return 127, redact(f"无法启动命令：{exc}", secrets)
    try:
        raw, _ = process.communicate(timeout=timeout)
        returncode: Optional[int] = process.returncode
    except subprocess.TimeoutExpired:
        _kill_tree(process)
        try:
            raw, _ = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            raw = b""
        returncode = None
    output = raw.decode("utf-8", errors="replace")[-OUTPUT_TAIL_CHARS:]
    return returncode, redact(output, secrets)


def _kill_tree(process: subprocess.Popen) -> None:
    """结束命令及其启动的全部子进程；只结束直接子进程时，孙进程会一直占着输出管道。"""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
            )
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        process.kill()
    except OSError:
        pass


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
