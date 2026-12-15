"""确定性验收：在执行者工作区里依次执行子任务的验收条件。

命令以参数列表启动（不经 shell），开头的 `python` 换成当前解释器，产物目录里的
`python.bat` 之类无法顶替；带超时，超时后结束整棵进程树（沿用 `bash` 工具的做法）；
子进程环境去掉名称像密钥的变量，输出中的密钥值被遮盖。执行者自己的说法不参与判定。
"""

from __future__ import annotations

import asyncio
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Sequence, Union

from fractalclaw.common.commands import split_command
from fractalclaw.common.environment import is_environment_exit
from fractalclaw.common.redact import is_secret_name, redact, secret_values
from fractalclaw.tools.builtin.bash import _kill_process_tree, _new_process_group_kwargs

from .protocol import CommandCheck, ExistsCheck, MatchesCheck

OUTPUT_TAIL_CHARS = 2000

AnyCheck = Union[ExistsCheck, MatchesCheck, CommandCheck]


@dataclass
class CheckResult:
    check: str
    passed: bool
    detail: str
    output: str = ""
    # 操作系统层面的失败（如 0xC0000142），与产物无关；见 common/environment.py
    environment: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "check": self.check,
            "passed": self.passed,
            "environment": self.environment,
            "detail": self.detail,
            "output": self.output,
        }


@dataclass
class VerificationResult:
    results: list[CheckResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.results)

    @property
    def environment_error(self) -> bool:
        return any(r.environment for r in self.results)

    def failures(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed]


async def verify(checks: Sequence[AnyCheck], workdir: Union[str, Path]) -> VerificationResult:
    """依次执行全部检查（不在第一条失败时停下，便于把全部失败原因交给修复）。"""
    root = Path(workdir)
    result = VerificationResult()
    for check in checks:
        if isinstance(check, CommandCheck):
            result.results.append(await _run_command_check(check, root))
        else:
            result.results.append(_run_file_check(check, root))
    return result


def _resolves_inside(target: Path, root: Path) -> bool:
    try:
        target.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _run_file_check(check: Union[ExistsCheck, MatchesCheck], root: Path) -> CheckResult:
    target = root / check.path
    if target.is_symlink() or not _resolves_inside(target, root):
        return CheckResult(check.describe(), False, f"路径是符号链接或指向工作区之外：{check.path}")
    if not target.is_file():
        return CheckResult(check.describe(), False, f"文件不存在：{check.path}")
    if isinstance(check, ExistsCheck):
        return CheckResult(check.describe(), True, "文件存在")
    content = target.read_text(encoding="utf-8", errors="replace")
    if re.search(check.pattern, content, re.MULTILINE):
        return CheckResult(check.describe(), True, "内容匹配")
    return CheckResult(check.describe(), False, f"内容不匹配 /{check.pattern}/")


def _command_env() -> dict[str, str]:
    return {name: value for name, value in os.environ.items() if not is_secret_name(name)}


async def _run_command_check(check: CommandCheck, root: Path) -> CheckResult:
    try:
        argv = split_command(check.command)
    except ValueError as exc:
        return CheckResult(check.describe(), False, f"命令无法解析：{exc}")
    if argv[0] in ("python", "python3"):
        argv[0] = sys.executable

    secrets = secret_values()
    started_at = time.time()
    try:
        process = await asyncio.create_subprocess_exec(
            *argv,
            cwd=str(root),
            env=_command_env(),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            **_new_process_group_kwargs(),
        )
    except OSError as exc:
        return CheckResult(check.describe(), False, redact(f"无法启动命令：{exc}", secrets))

    communicate = asyncio.ensure_future(process.communicate())
    try:
        raw, _ = await asyncio.wait_for(asyncio.shield(communicate), timeout=check.timeout)
    except asyncio.TimeoutError:
        await _kill_process_tree(process, started_at)
        try:
            raw, _ = await asyncio.wait_for(communicate, timeout=2)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            communicate.cancel()
            raw = b""
        output = _tail(raw, secrets)
        return CheckResult(check.describe(), False, f"超时（{check.timeout:g} 秒）", output)
    except asyncio.CancelledError:
        await _kill_process_tree(process, started_at)
        communicate.cancel()
        raise

    output = _tail(raw, secrets)
    if is_environment_exit(process.returncode):
        return CheckResult(
            check.describe(),
            False,
            f"环境错误：退出码 {process.returncode:#x}（操作系统层面的失败，不是产物的问题）",
            output,
            environment=True,
        )
    return CheckResult(
        check.describe(), process.returncode == 0, f"退出码 {process.returncode}", output
    )


def _tail(raw: Optional[bytes], secrets: list[str]) -> str:
    text = (raw or b"").decode("utf-8", errors="replace")[-OUTPUT_TAIL_CHARS:]
    return str(redact(text, secrets))
