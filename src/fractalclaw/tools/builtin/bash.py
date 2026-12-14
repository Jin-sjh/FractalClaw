"""Shell command execution tool for FractalClaw."""

from __future__ import annotations

import asyncio
import logging
import os
import platform
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

from pydantic import Field

from fractalclaw.common.commands import CommandDeniedError, resolve_restricted
from fractalclaw.tools.base import BaseTool, ToolParameters, ToolResult
from fractalclaw.tools.context import ToolContext
from fractalclaw.tools.output import OutputHandler
from fractalclaw.tools.permission import PermissionRequest

logger = logging.getLogger(__name__)


class BashParameters(ToolParameters):
    """Parameters for the bash tool."""

    command: str = Field(description="The command to execute")
    timeout: Optional[int] = Field(default=120, description="Timeout in seconds")
    cwd: Optional[str] = Field(default=None, description="Working directory for command execution")
    env: Optional[Dict[str, str]] = Field(default=None, description="Environment variables")


class BashTool(BaseTool):
    """Tool for executing shell commands.

    This tool executes shell commands with configurable timeout and working directory.
    It captures both stdout and stderr.
    """

    name = "bash"
    description = "Execute a shell command and return the output."
    parameters_model = BashParameters
    category = "execution"
    tags = ["shell", "command", "execute"]

    DEFAULT_TIMEOUT = 120
    MAX_OUTPUT_LENGTH = 50000
    TIMEOUT_MARGIN = 10

    def get_timeout(self, params: Optional[ToolParameters]) -> Optional[float]:
        """总超时为本次命令超时加余量，不提前截断命令自身的超时。"""
        command_timeout = getattr(params, "timeout", None) or self.DEFAULT_TIMEOUT
        return command_timeout + self.TIMEOUT_MARGIN

    async def execute(self, params: BashParameters, ctx: ToolContext) -> ToolResult:
        """Execute the bash tool.

        Args:
            params: Validated parameters
            ctx: Execution context

        Returns:
            ToolResult with command output
        """
        if hasattr(ctx, 'permission_manager') and ctx.permission_manager:
            is_safe, reason = ctx.permission_manager.validate_command(params.command)
            if not is_safe:
                logger.warning(f"Command blocked by security policy: {reason}")
                return ToolResult.error(
                    title="bash",
                    error_message=f"Command blocked by security policy: {reason}",
                )
        
        auth = ctx.authorization
        restricted_argv: Optional[list[str]] = None
        if auth is not None:
            denial: Optional[str] = None
            if auth.command_level == "closed":
                denial = "该执行者不允许执行命令"
            else:
                try:
                    restricted_argv = resolve_restricted(
                        params.command, auth.command_allowlist, auth.workspace
                    )
                except CommandDeniedError as exc:
                    denial = str(exc)
            if denial is not None:
                ctx.audit(
                    {
                        "kind": "command_denied" if auth.enforcing else "command_outside_policy",
                        "tool": self.name,
                        "command": params.command[:200],
                        "reason": denial,
                        "decision": "denied" if auth.enforcing else "allowed",
                        "mode": auth.mode,
                    }
                )
                if auth.enforcing:
                    return ToolResult.error(
                        title="bash", error_message=f"命令被拒绝：{denial}"
                    )
            if not auth.enforcing:
                restricted_argv = None
            else:
                # 受限模式：工作目录固定为工作区，cwd 和 env 参数被忽略
                params = params.model_copy(update={"cwd": auth.workspace, "env": None})

        logger.info(f"Executing bash command: {params.command[:100]}...")
        
        await ctx.ask_permission(PermissionRequest.for_bash_command(params.command))

        timeout = params.timeout or self.DEFAULT_TIMEOUT
        cwd = params.cwd

        if not cwd and ctx.workspace_path:
            cwd = ctx.workspace_path

        if cwd:
            if hasattr(ctx, 'permission_manager') and ctx.permission_manager:
                is_allowed, reason = ctx.permission_manager.validate_path(cwd, "write")
                if not is_allowed:
                    logger.warning(f"Working directory blocked: {reason}")
                    return ToolResult.error(
                        title="bash",
                        error_message=f"Working directory blocked: {reason}",
                    )
            
            cwd_path = Path(cwd)
            if not cwd_path.exists():
                return ToolResult.error(
                    title="bash",
                    error_message=f"Working directory does not exist: {cwd}",
                )
            cwd = str(cwd_path.absolute())

        env = os.environ.copy()
        scrub = ctx.scrub_env or restricted_argv is not None
        if scrub:
            removed = _scrub_secrets(env)
            if removed:
                ctx.audit(
                    {
                        "kind": "secret_env_scrubbed",
                        "tool": self.name,
                        "names": removed,
                        "once_key": "secret_env_scrubbed",
                    }
                )
        if params.env:
            env.update(params.env)
        if not scrub:
            _audit_secret_env(ctx, env, self.name)

        try:
            if restricted_argv is not None:
                process = await asyncio.create_subprocess_exec(
                    *restricted_argv,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd=cwd,
                    env=env,
                    **_new_process_group_kwargs(),
                )
            else:
                process = await asyncio.create_subprocess_shell(
                    params.command,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd=cwd,
                    env=env,
                    **_new_process_group_kwargs(),
                )

            outcome, stdout, stderr = await _communicate(process, timeout, ctx)
            if outcome == "timeout":
                logger.warning(f"Command timed out after {timeout} seconds: {params.command[:50]}")
                return ToolResult.error(
                    title="bash",
                    error_message=f"Command timed out after {timeout} seconds",
                )
            if outcome == "cancelled":
                logger.warning(f"Command cancelled: {params.command[:50]}")
                return ToolResult.error(
                    title="bash",
                    error_message="Command cancelled",
                    cancelled=True,
                )

            stdout_str = stdout.decode("utf-8", errors="replace")
            stderr_str = stderr.decode("utf-8", errors="replace")

            output_parts = []
            if stdout_str.strip():
                output_parts.append(f"stdout:\n{stdout_str}")
            if stderr_str.strip():
                output_parts.append(f"stderr:\n{stderr_str}")

            combined_output = "\n\n".join(output_parts) if output_parts else "(no output)"

            truncated = OutputHandler.truncate(combined_output, self.MAX_OUTPUT_LENGTH)

            return ToolResult(
                title=params.command[:50],
                output=truncated.content,
                metadata={
                    "exit_code": process.returncode,
                    "truncated": truncated.truncated,
                    "timeout": timeout,
                    "cwd": cwd or os.getcwd(),
                },
            )

        except Exception as e:
            return ToolResult.error(
                title="bash",
                error_message=f"Failed to execute command: {e}",
            )


def _scrub_secrets(env: Dict[str, str]) -> list[str]:
    """从继承的环境中去掉名称像密钥的变量，返回被去掉的名称（不含值）。"""
    from fractalclaw.common.redact import is_secret_name

    names = sorted(name for name in env if is_secret_name(name))
    for name in names:
        del env[name]
    return names


def _audit_secret_env(ctx: ToolContext, env: Dict[str, str], tool: str) -> None:
    """子进程环境中有名称像密钥的变量时上报一次审计，只列名称、不含值；环境本身不改。"""
    from fractalclaw.common.redact import is_secret_name

    names = sorted(name for name in env if is_secret_name(name))
    if names:
        ctx.audit(
            {
                "kind": "secret_env_inherited",
                "tool": tool,
                "names": names,
                "once_key": "secret_env_inherited",
            }
        )


def _new_process_group_kwargs() -> dict:
    """让命令在独立的进程组中运行，终止时能连同它启动的子进程一起结束。"""
    if os.name == "nt":
        import subprocess

        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _terminate_tree_windows(root_pid: int, root_exited_since: Optional[float] = None) -> bool:
    """用进程快照找出 root_pid 的全部后代并逐个终止。成功返回 True，失败时由调用方退回 taskkill。

    root_exited_since 不为空表示 shell 已退出：其 PID 可能已被复用，所以不终止 root_pid 本身，
    只终止在该时间（命令启动时刻，Unix 秒）之后创建的子进程。

    taskkill 在本机上需要 2 秒以上，直接调用 Win32 接口可以立即结束。
    """
    try:
        import ctypes
        from ctypes import wintypes

        TH32CS_SNAPPROCESS = 0x00000002
        PROCESS_TERMINATE = 0x0001

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_wchar * 260),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.OpenProcess.restype = wintypes.HANDLE
        snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if not snapshot or snapshot == wintypes.HANDLE(-1).value:
            return False
        children: dict[int, list[int]] = {}
        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
            while ok:
                children.setdefault(entry.th32ParentProcessID, []).append(entry.th32ProcessID)
                ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snapshot)

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

        def created_at(pid: int) -> Optional[int]:
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not handle:
                return None
            try:
                times = [wintypes.FILETIME() for _ in range(4)]
                if not kernel32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                    return None
                return (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
            finally:
                kernel32.CloseHandle(handle)

        # PID 会被复用：只把创建时间不早于父进程的进程当作它的子进程
        order: list[int] = []
        if root_exited_since is None:
            root_created = created_at(root_pid)
        else:
            # FILETIME：1601 年起的 100 纳秒数；留 1 秒余量
            root_created = int((root_exited_since - 1 + 11644473600) * 10_000_000)
        stack = [(root_pid, root_created)]
        while stack:
            pid, parent_created = stack.pop()
            order.append(pid)
            for child in children.get(pid, []):
                if child in order or child == pid:
                    continue
                child_created = created_at(child)
                if parent_created is not None and (child_created is None or child_created < parent_created):
                    continue
                stack.append((child, child_created))
        # 先终止后代，最后终止 shell
        if root_exited_since is not None:
            order.remove(root_pid)
        for pid in reversed(order):
            handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
            if handle:
                kernel32.TerminateProcess(handle, 1)
                kernel32.CloseHandle(handle)
        return True
    except Exception:
        return False


async def _kill_process_tree(process: asyncio.subprocess.Process, started_at: float) -> None:
    """终止 shell 及其启动的全部子进程。只杀 shell 时，孙进程会继续占用输出管道。

    shell 已经退出时也要清理：后台启动的子进程（`cmd &`、`start /b`）比 shell 活得久。
    """
    try:
        if os.name == "nt":
            exited_since = None if process.returncode is None else started_at
            if not _terminate_tree_windows(process.pid, exited_since):
                killer = await asyncio.create_subprocess_exec(
                    "taskkill", "/F", "/T", "/PID", str(process.pid),
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                await killer.wait()
        else:
            import signal

            # 进程组 ID 等于 shell 的 PID（start_new_session），shell 退出后组内进程仍可寻址
            os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, OSError):
        pass
    if process.returncode is None:
        try:
            process.kill()
        except ProcessLookupError:
            pass
    try:
        await asyncio.wait_for(process.wait(), timeout=5)
    except asyncio.TimeoutError:
        logger.warning("Process %s did not exit after kill", process.pid)


async def _communicate(
    process: asyncio.subprocess.Process,
    timeout: float,
    ctx: ToolContext,
) -> tuple[str, bytes, bytes]:
    """等待命令结束，期间响应取消。返回 (结果, stdout, stderr)，结果为 done、timeout 或 cancelled。"""
    loop = asyncio.get_running_loop()
    started_at = time.time()
    deadline = loop.time() + timeout
    communicate = asyncio.ensure_future(process.communicate())
    try:
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                outcome = "timeout"
                break
            done, _ = await asyncio.wait({communicate}, timeout=min(0.1, remaining))
            if done:
                stdout, stderr = communicate.result()
                return "done", stdout, stderr
            if ctx.is_aborted():
                outcome = "cancelled"
                break
    except asyncio.CancelledError:
        await _kill_process_tree(process, started_at)
        communicate.cancel()
        raise
    await _kill_process_tree(process, started_at)
    try:
        await asyncio.wait_for(communicate, timeout=2)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        communicate.cancel()
    return outcome, b"", b""


class ListDirectoryParameters(ToolParameters):
    """Parameters for the list directory tool."""

    path: str = Field(description="The directory path to list")
    show_hidden: Optional[bool] = Field(default=False, description="Show hidden files")
    recursive: Optional[bool] = Field(default=False, description="List recursively")


class ListDirectoryTool(BaseTool):
    """Tool for listing directory contents.

    This tool lists the contents of a directory with optional recursion.
    """

    name = "list_directory"
    description = "List the contents of a directory."
    parameters_model = ListDirectoryParameters
    category = "filesystem"
    tags = ["directory", "list", "files"]

    async def execute(self, params: ListDirectoryParameters, ctx: ToolContext) -> ToolResult:
        """Execute the list directory tool.

        Args:
            params: Validated parameters
            ctx: Execution context

        Returns:
            ToolResult with directory listing
        """
        await ctx.ask_permission(PermissionRequest.for_file_read(params.path))
        # list_directory 的相对路径以进程当前目录为基准（现有行为），按实际访问的路径判定
        ctx.check_path(os.path.abspath(params.path), "read", self.name, original=params.path)

        path = Path(params.path)

        if not path.exists():
            return ToolResult.error(
                title=path.name,
                error_message=f"Directory not found: {params.path}",
            )

        if not path.is_dir():
            return ToolResult.error(
                title=path.name,
                error_message=f"Path is not a directory: {params.path}",
            )

        try:
            entries = []

            if params.recursive:
                for root, dirs, files in os.walk(path):
                    root_path = Path(root)
                    rel_root = root_path.relative_to(path)

                    if not params.show_hidden:
                        dirs[:] = [d for d in dirs if not d.startswith(".")]

                    for d in sorted(dirs):
                        if params.show_hidden or not d.startswith("."):
                            entries.append(f"{rel_root / d}/")

                    for f in sorted(files):
                        if params.show_hidden or not f.startswith("."):
                            entries.append(str(rel_root / f))
            else:
                for item in sorted(path.iterdir()):
                    if params.show_hidden or not item.name.startswith("."):
                        if item.is_dir():
                            entries.append(f"{item.name}/")
                        else:
                            entries.append(item.name)

            output = "\n".join(entries) if entries else "(empty directory)"

            return ToolResult(
                title=path.name,
                output=output,
                metadata={
                    "path": str(path.absolute()),
                    "count": len(entries),
                    "recursive": params.recursive,
                    "show_hidden": params.show_hidden,
                },
            )

        except PermissionError:
            return ToolResult.error(
                title=path.name,
                error_message=f"Permission denied: {params.path}",
            )
        except Exception as e:
            return ToolResult.error(
                title=path.name,
                error_message=f"Failed to list directory: {e}",
            )
