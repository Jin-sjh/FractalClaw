"""单一的路径判定：给定路径和工作区，判断规范化后的路径是否在工作区之内。

判定在解析 ``..`` 和符号链接之后进行，用路径的层级关系比较，不用字符串前缀。
本模块只依赖标准库。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Union

PathLike = Union[str, Path]


@dataclass(frozen=True)
class PathJudgement:
    original: str
    resolved: Path
    workspace: Path
    inside: bool


def judge_path(path: PathLike, workspace: PathLike) -> PathJudgement:
    """相对路径以工作区为基准；返回解析后的绝对路径以及它是否在工作区之内（含工作区自身）。"""
    workspace_resolved = Path(workspace).resolve()
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = workspace_resolved / candidate
    resolved = candidate.resolve()
    inside = resolved == workspace_resolved or workspace_resolved in resolved.parents
    return PathJudgement(
        original=str(path),
        resolved=resolved,
        workspace=workspace_resolved,
        inside=inside,
    )
