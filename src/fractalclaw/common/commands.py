"""命令串的拆分和可执行名的提取，验收命令与受限命令执行共用。"""

from __future__ import annotations

import posixpath
import shlex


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
