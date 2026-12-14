"""命令串的拆分和可执行名的提取，验收命令与受限命令执行共用。"""

from __future__ import annotations

import os
import posixpath
import shlex
import shutil
import sys
from pathlib import Path
from typing import Iterable, Optional


def split_command(command: str) -> list[str]:
    """按 POSIX 规则把命令拆成参数列表，不经过 shell。"""
    argv = shlex.split(command or "", posix=True)
    if not argv:
        raise ValueError("命令为空")
    return argv


def executable_name(argv0: str) -> str:
    """取可执行文件的基名，小写，去掉 .exe/.cmd/.bat 后缀。"""
    name = posixpath.basename(argv0.replace("\\", "/")).lower()
    for suffix in (".exe", ".cmd", ".bat"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
    return name


_PYTHON_NAMES = ("python", "python3")


class CommandDeniedError(Exception):
    """命令不符合受限执行的规则。"""


def resolve_restricted(
    command: str,
    allowlist: Iterable[str],
    workspace: Optional[str],
    path_env: Optional[str] = None,
) -> list[str]:
    """把命令解析成可直接交给 exec 的参数列表（argv[0] 是解析后的可执行文件）。

    规则：不经 shell；第一个参数不含路径分隔符；名字（去掉 .exe 等后缀）在白名单内；
    python、python3 换成当前解释器（Windows 会先在当前目录找裸的 python，工作区里放一个
    python.exe 就会被执行）；其余名字在去掉工作区的 PATH 上解析，解析结果在工作区内也拒绝。
    不满足时抛 CommandDeniedError，信息给模型看。
    """
    try:
        argv = split_command(command)
    except ValueError as exc:
        raise CommandDeniedError(f"命令无法解析：{exc}") from exc
    first = argv[0]
    if "/" in first or "\\" in first:
        raise CommandDeniedError(f"不允许带路径的程序名：{first}")
    name = executable_name(first)
    allowed = {item.lower() for item in allowlist}
    if name not in allowed:
        listed = ", ".join(sorted(allowed))
        raise CommandDeniedError(f"程序 {name} 不在允许的列表内（允许：{listed}）")

    if name in _PYTHON_NAMES:
        return [sys.executable, *argv[1:]]

    workspace_resolved = Path(workspace).resolve() if workspace else None
    entries = (path_env if path_env is not None else os.environ.get("PATH", "")).split(os.pathsep)
    kept = []
    for entry in entries:
        if not entry:
            continue
        if workspace_resolved is not None:
            resolved = Path(entry).resolve()
            if resolved == workspace_resolved or workspace_resolved in resolved.parents:
                continue
        kept.append(entry)
    found = shutil.which(name, path=os.pathsep.join(kept))
    if found is None:
        raise CommandDeniedError(f"找不到程序 {name}")
    if found.lower().endswith((".cmd", ".bat")):
        raise CommandDeniedError(f"程序 {name} 是批处理脚本，会经 cmd.exe 解释参数，已拒绝")
    if workspace_resolved is not None:
        found_path = Path(found).resolve()
        if workspace_resolved in found_path.parents:
            raise CommandDeniedError(f"程序 {name} 解析到了工作区内，已拒绝")
    return [found, *argv[1:]]
