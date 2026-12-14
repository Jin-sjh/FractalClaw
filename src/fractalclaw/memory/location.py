"""全局记忆的位置：用户目录（`FRACTALCLAW_HOME`，缺省 `~/.fractalclaw`）与旧的包内目录。

`global_memory_path` 配置项指定的位置始终优先，不经过本模块，也不触发迁移。
"""

from __future__ import annotations

import os
from pathlib import Path

HOME_ENV = "FRACTALCLAW_HOME"

# 旧的默认位置：<包目录>/content（其下是 memory）
LEGACY_CONTENT_PATH = Path(__file__).resolve().parent.parent / "content"

# 默认位置是否在用户目录（m4-secure-defaults 起为 True）。
# 回退：设 global_memory_path 指向旧的包目录 src/fractalclaw/content
DEFAULT_IN_USER_DIR = True


def user_home() -> Path:
    """用户目录：环境变量 FRACTALCLAW_HOME，否则 ~/.fractalclaw。"""
    override = os.environ.get(HOME_ENV)
    if override:
        return Path(override)
    return Path.home() / ".fractalclaw"


def default_content_path() -> Path:
    """没有配置 global_memory_path 时全局记忆所在的上一级目录（其下是 memory）。"""
    return user_home() if DEFAULT_IN_USER_DIR else LEGACY_CONTENT_PATH
