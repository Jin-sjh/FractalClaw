"""规划协议：计划、子任务和验收条件的结构，以及计划的代码校验。

规划者（强模型）以 JSON 填写计划，代码负责校验；校验不通过的计划不会被执行。
任务说明与节点报告由代码生成，见 `orchestrator.py`。
"""

from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass, field
from typing import Annotated, Iterable, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_core import ErrorDetails

from fractalclaw.common.commands import executable_name, split_command  # noqa: F401

PROTOCOL_VERSION = 1
DEFAULT_COMMAND_TIMEOUT = 60.0
MAX_COMMAND_TIMEOUT = 600.0

_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*\n(.*)\n\s*```\s*$", re.DOTALL)
_DRIVE = re.compile(r"^[a-zA-Z]:")


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ExistsCheck(_Model):
    kind: Literal["exists"]
    path: str

    def describe(self) -> str:
        return f"存在 {self.path}"


class MatchesCheck(_Model):
    kind: Literal["matches"]
    path: str
    pattern: str

    def describe(self) -> str:
        return f"{self.path} 匹配 /{self.pattern}/"


class CommandCheck(_Model):
    kind: Literal["command"]
    command: str
    timeout: float = Field(default=DEFAULT_COMMAND_TIMEOUT, gt=0, le=MAX_COMMAND_TIMEOUT)

    def describe(self) -> str:
        return f"运行 {self.command}"


Check = Annotated[Union[ExistsCheck, MatchesCheck, CommandCheck], Field(discriminator="kind")]


class Subtask(_Model):
    id: str = Field(min_length=1)
    type: str = Field(min_length=1)
    goal: str = Field(min_length=1)
    depends_on: list[str] = Field(default_factory=list)
    outputs: list[str]
    checks: list[Check]

    def all_checks(self) -> list[Union[ExistsCheck, MatchesCheck, CommandCheck]]:
        """每个声明产物自动附加一条存在性检查，放在规划者写的检查之前。"""
        declared = {c.path for c in self.checks if isinstance(c, ExistsCheck)}
        implicit = [ExistsCheck(kind="exists", path=p) for p in self.outputs if p not in declared]
        return [*implicit, *self.checks]


class Plan(_Model):
    protocol_version: int = PROTOCOL_VERSION
    interface_contract: str = ""
    subtasks: list[Subtask] = Field(min_length=1)

    def get(self, subtask_id: str) -> Subtask:
        for s in self.subtasks:
            if s.id == subtask_id:
                return s
        raise KeyError(subtask_id)


@dataclass
class ValidationResult:
    plan: Optional[Plan] = None
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.plan is not None and not self.errors


# 框架自己使用的目录和文件：快照时跳过，计划不能把产物或验收指向它们
FRAMEWORK_DIRS = frozenset({".monitor", ".harness", "memory", "agents", "__pycache__"})
CONTRACT_FILE = "CONTRACT.md"


def normalize_path(path: str) -> Optional[str]:
    """把产物路径规范成工作区内的相对 POSIX 路径。

    越出工作区、为绝对路径、或落在框架目录和接口约定文件上时返回 None。
    """
    raw = (path or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or _DRIVE.match(raw):
        return None
    normalized = posixpath.normpath(raw)
    if normalized in (".", "") or normalized == ".." or normalized.startswith("../"):
        return None
    first = normalized.split("/", 1)[0]
    if first in FRAMEWORK_DIRS or normalized == CONTRACT_FILE:
        return None
    return normalized


def parse_and_validate(
    text: Optional[str],
    catalog_types: Iterable[str],
    allowlist: Iterable[str],
) -> ValidationResult:
    """解析规划者的回复并校验。返回的错误是给规划者看的，指出具体的子任务和字段。"""
    if text is None or not text.strip():
        return ValidationResult(errors=["计划内容为空，请只输出一个 JSON 对象"])

    body = text.strip()
    fenced = _FENCE.match(body)
    if fenced:
        body = fenced.group(1)
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        return ValidationResult(errors=[f"计划不是合法的 JSON：{exc.msg}（第 {exc.lineno} 行）"])

    try:
        plan = Plan.model_validate(data)
    except ValidationError as exc:
        return ValidationResult(errors=[_format_pydantic_error(e) for e in exc.errors()])

    errors: list[str] = []
    types = set(catalog_types)
    allowed = {executable_name(a) for a in allowlist}

    ids = [s.id for s in plan.subtasks]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        errors.append(f"子任务标识重复：{duplicates}")

    known = set(ids)
    for s in plan.subtasks:
        if s.type not in types:
            errors.append(
                f"子任务 {s.id} 的类型 {s.type!r} 不在类型目录中，可用类型：{sorted(types)}"
            )
        for dep in s.depends_on:
            if dep not in known:
                errors.append(f"子任务 {s.id} 依赖的 {dep!r} 不存在")
        errors.extend(_check_outputs(s))
        errors.extend(_check_checks(s, allowed))

    cycle = _find_cycle(plan)
    if cycle:
        errors.append(f"子任务的依赖成环：{' -> '.join(cycle)}")
    elif not duplicates:
        errors.extend(_check_overlaps(plan))

    if errors:
        return ValidationResult(errors=errors)
    return ValidationResult(plan=plan)


def _format_pydantic_error(error: ErrorDetails) -> str:
    location = ".".join(str(part) for part in error.get("loc", ()))
    return f"计划字段 {location or '(根)'} 不合法：{error.get('msg', '')}"


def _check_outputs(s: Subtask) -> list[str]:
    errors = []
    if not s.outputs:
        errors.append(f"子任务 {s.id} 没有声明产物（outputs 至少一个）")
    normalized = []
    for path in s.outputs:
        norm = normalize_path(path)
        if norm is None:
            errors.append(f"子任务 {s.id} 的产物路径 {path!r} 必须是工作区内的相对路径")
        else:
            normalized.append(norm)
    if not errors:
        s.outputs = normalized
    return errors


def _check_checks(s: Subtask, allowed: set[str]) -> list[str]:
    errors = []
    if not any(isinstance(c, (MatchesCheck, CommandCheck)) for c in s.checks):
        errors.append(
            f"子任务 {s.id} 至少需要一条 matches 或 command 类的验收条件，只检查产物存在不够"
        )
    for check in s.checks:
        if isinstance(check, (ExistsCheck, MatchesCheck)):
            norm = normalize_path(check.path)
            if norm is None:
                errors.append(f"子任务 {s.id} 的验收路径 {check.path!r} 必须是工作区内的相对路径")
                continue
            check.path = norm
        if isinstance(check, MatchesCheck):
            try:
                re.compile(check.pattern)
            except re.error as exc:
                errors.append(f"子任务 {s.id} 的正则 {check.pattern!r} 无法编译：{exc}")
        if isinstance(check, CommandCheck):
            try:
                argv = split_command(check.command)
            except ValueError as exc:
                errors.append(f"子任务 {s.id} 的验收命令 {check.command!r} 无法解析：{exc}")
                continue
            if "/" in argv[0] or "\\" in argv[0]:
                errors.append(
                    f"子任务 {s.id} 的验收命令 {check.command!r} 的程序名不能带路径，"
                    "只能写 allowlist 里的程序名"
                )
            elif executable_name(argv[0]) not in allowed:
                errors.append(
                    f"子任务 {s.id} 的验收命令 {check.command!r} 使用了不允许的程序，"
                    f"只允许：{sorted(allowed)}"
                )
            else:
                errors.extend(_check_python_snippet(s.id, check.command, argv))
    return errors


def _check_python_snippet(subtask_id: str, command: str, argv: list[str]) -> list[str]:
    """`python -c "代码"` 的代码必须能编译。只编译、不执行；语法错误在计划阶段退回规划者。"""
    if executable_name(argv[0]) != "python" or len(argv) < 3 or argv[1] != "-c":
        return []
    try:
        compile(argv[2], "<check>", "exec")
    except SyntaxError as exc:
        where = f"（代码第 {exc.lineno} 行）" if exc.lineno else ""
        return [
            f"子任务 {subtask_id} 的验收命令 {command!r} 中的 Python 代码有语法错误："
            f"{exc.msg}{where}。try/except 等复合语句不能写在同一行，请拆成多行，或改用 .py 文件"
        ]
    except ValueError as exc:
        return [f"子任务 {subtask_id} 的验收命令 {command!r} 中的 Python 代码无法编译：{exc}"]
    return []


def _find_cycle(plan: Plan) -> Optional[list[str]]:
    graph = {s.id: [d for d in s.depends_on] for s in plan.subtasks}
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> Optional[list[str]]:
        state[node] = 1
        stack.append(node)
        for dep in graph.get(node, []):
            if dep not in graph:
                continue
            if state.get(dep) == 1:
                return stack[stack.index(dep):] + [dep]
            if state.get(dep) is None:
                found = visit(dep)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for node in graph:
        if state.get(node) is None:
            found = visit(node)
            if found:
                return found
    return None


def ancestors(plan: Plan) -> dict[str, set[str]]:
    """每个子任务直接和传递依赖的全部上游。要求计划无环。"""
    graph = {s.id: list(s.depends_on) for s in plan.subtasks}
    memo: dict[str, set[str]] = {}

    def collect(node: str) -> set[str]:
        if node in memo:
            return memo[node]
        result: set[str] = set()
        for dep in graph.get(node, []):
            if dep in graph:
                result.add(dep)
                result |= collect(dep)
        memo[node] = result
        return result

    return {node: collect(node) for node in graph}


def _check_overlaps(plan: Plan) -> list[str]:
    ups = ancestors(plan)
    errors = []
    subtasks = plan.subtasks
    for i, a in enumerate(subtasks):
        for b in subtasks[i + 1:]:
            if a.id in ups[b.id] or b.id in ups[a.id]:
                continue
            shared = sorted({p.casefold() for p in a.outputs} & {p.casefold() for p in b.outputs})
            if shared:
                errors.append(
                    f"子任务 {a.id} 和 {b.id} 之间没有依赖关系，却声明了相同的产物 {shared}；"
                    "请合并为一个子任务，或让其中一个依赖另一个"
                )
    return errors
