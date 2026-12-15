"""识别操作系统层面的进程失败（环境错误），与被验收的代码无关。

Windows 上进程的退出码取自 NTSTATUS：严重度位为 11（0xC0000000 起）的是系统错误，
例如 0xC0000142（DLL 初始化失败）。这类失败不说明产物有问题，不应让执行者去修，
也不应计入模型的成功率。
"""

from __future__ import annotations

from typing import Optional

_NTSTATUS_ERROR_MASK = 0xC0000000


def is_environment_exit(returncode: Optional[int]) -> bool:
    """退出码是 Windows NTSTATUS 错误（0xC0000000 及以上，严重度位为 11）时为 True。

    None（超时、无法启动）和普通的非零退出码（1、2 等）都不是环境错误。
    """
    if returncode is None or returncode < 0:
        return False
    return (returncode & _NTSTATUS_ERROR_MASK) == _NTSTATUS_ERROR_MASK
