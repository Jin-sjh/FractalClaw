"""治理与安全配置、执行者的授权对象。

`governance.mode` 只对 v2 路径带授权的执行者生效；legacy 路径的节点没有授权，任何取值下都只审计。
命令执行的"受限"级别不是沙箱：白名单内的解释器仍可访问任意路径和网络。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

GOVERNANCE_MODES = ("audit", "enforce")
COMMAND_LEVELS = ("closed", "restricted")
DEFAULT_GOVERNANCE_MODE = "enforce"
DEFAULT_SCRUB_SUBPROCESS_ENV = True
DEFAULT_COMMAND_ALLOWLIST = ("python",)


class GovernanceConfigError(ValueError):
    """governance 或 security 配置段不合法。"""


@dataclass(frozen=True)
class GovernanceConfig:
    mode: str = DEFAULT_GOVERNANCE_MODE

    @classmethod
    def from_dict(cls, raw: Optional[dict[str, Any]]) -> "GovernanceConfig":
        raw = dict(raw or {})
        unknown = set(raw) - {"mode"}
        if unknown:
            raise GovernanceConfigError(f"governance 配置段有未知的键：{sorted(unknown)}")
        mode = raw.get("mode", DEFAULT_GOVERNANCE_MODE)
        if mode not in GOVERNANCE_MODES:
            raise GovernanceConfigError(
                f"governance.mode 的取值 {mode!r} 不合法，合法取值为 {', '.join(GOVERNANCE_MODES)}"
            )
        return cls(mode=mode)


@dataclass(frozen=True)
class SecurityConfig:
    scrub_subprocess_env: bool = DEFAULT_SCRUB_SUBPROCESS_ENV

    @classmethod
    def from_dict(cls, raw: Optional[dict[str, Any]]) -> "SecurityConfig":
        raw = dict(raw or {})
        unknown = set(raw) - {"scrub_subprocess_env"}
        if unknown:
            raise GovernanceConfigError(f"security 配置段有未知的键：{sorted(unknown)}")
        value = raw.get("scrub_subprocess_env", DEFAULT_SCRUB_SUBPROCESS_ENV)
        if not isinstance(value, bool):
            raise GovernanceConfigError(
                f"security.scrub_subprocess_env 必须是布尔值，收到 {value!r}"
            )
        return cls(scrub_subprocess_env=value)


class AuthorizationError(ValueError):
    """子授权超出父授权（违反 I2）。"""


_COMMAND_RANK = {"closed": 0, "restricted": 1}


def _within(path: str, roots: tuple[str, ...]) -> bool:
    from pathlib import Path

    target = Path(path)
    return any(target == Path(root) or target.is_relative_to(Path(root)) for root in roots)


def check_subset(child: "Authorization", parent: "Authorization") -> None:
    """I2：子授权必须是父授权的子集（路径、模式、命令级别、白名单）；超出即抛错。"""
    # enforce 比 audit 严格：父授权强制时，子授权不能放宽为审计
    if parent.enforcing and not child.enforcing:
        raise AuthorizationError("父授权为强制模式，子授权放宽为审计")
    for path in child.readable:
        if not _within(path, parent.readable):
            raise AuthorizationError(f"子授权可读路径 {path} 不在父授权可读范围内")
    for path in child.writable:
        if not _within(path, parent.writable):
            raise AuthorizationError(f"子授权可写路径 {path} 不在父授权可写范围内")
    if _COMMAND_RANK.get(child.command_level, 0) > _COMMAND_RANK.get(parent.command_level, 0):
        raise AuthorizationError(
            f"子授权命令级别 {child.command_level} 高于父授权 {parent.command_level}"
        )
    extra = [p for p in child.command_allowlist if p not in parent.command_allowlist]
    if child.command_level != "closed" and extra:
        raise AuthorizationError(f"子授权白名单多出父授权没有的程序：{extra}")


@dataclass(frozen=True)
class Authorization:
    """v2 执行者的授权：构造时按工作区和类型生成，之后不可变。"""

    mode: str
    readable: tuple[str, ...]
    writable: tuple[str, ...]
    command_level: str = "closed"
    command_allowlist: tuple[str, ...] = DEFAULT_COMMAND_ALLOWLIST

    @property
    def enforcing(self) -> bool:
        return self.mode == "enforce"

    @property
    def workspace(self) -> Optional[str]:
        return self.writable[0] if self.writable else None
