"""harness 配置段：执行路径开关与 v2 路径的参数。

`protocol` 为 `legacy`（默认）时运行行为与引入本配置段之前一致；为 `v2` 时根节点走
强模型规划、执行者执行的路径（见 `fractalclaw.orchestration`）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

VALID_PROTOCOLS = ("legacy", "v2")
TIERS = ("strong", "small")
# 验收命令允许的可执行文件。v2 任务集的验收都是 `python -c ...`
DEFAULT_COMMAND_ALLOWLIST = ("python", "pytest")
_KNOWN_KEYS = {"protocol", "max_parallel", "retry_limit", "models", "command_allowlist", "ceiling"}
_CEILING_KEYS = {"command_level", "command_allowlist"}
# 根节点授权上限的静态默认值（I2）。写成常量而不是从类型目录算出：新增类型不能悄悄放宽上限
DEFAULT_CEILING_COMMAND_LEVEL = "restricted"
DEFAULT_CEILING_COMMAND_ALLOWLIST = ("python",)
VALID_CEILING_LEVELS = ("closed", "restricted")


class CeilingConfig:
    """根节点的授权上限：执行者的授权必须是它的子集。路径上限固定为根工作区。"""

    __slots__ = ("command_level", "command_allowlist")

    def __init__(
        self,
        command_level: str = DEFAULT_CEILING_COMMAND_LEVEL,
        command_allowlist: tuple[str, ...] = DEFAULT_CEILING_COMMAND_ALLOWLIST,
    ) -> None:
        self.command_level = command_level
        self.command_allowlist = tuple(command_allowlist)

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, CeilingConfig)
            and other.command_level == self.command_level
            and other.command_allowlist == self.command_allowlist
        )

    def __repr__(self) -> str:
        return f"CeilingConfig({self.command_level!r}, {self.command_allowlist!r})"

    @classmethod
    def from_dict(cls, raw: Optional[dict[str, Any]]) -> "CeilingConfig":
        if raw is None:
            return cls()
        if not isinstance(raw, dict):
            raise HarnessConfigError("harness.ceiling 必须是映射")
        unknown = set(raw) - _CEILING_KEYS
        if unknown:
            raise HarnessConfigError(f"harness.ceiling 有未知的键：{sorted(unknown)}")
        level = raw.get("command_level", DEFAULT_CEILING_COMMAND_LEVEL)
        if level not in VALID_CEILING_LEVELS:
            raise HarnessConfigError(
                f"harness.ceiling.command_level 的取值 {level!r} 不合法，"
                f"合法取值为 {', '.join(VALID_CEILING_LEVELS)}"
            )
        allowlist = raw.get("command_allowlist", list(DEFAULT_CEILING_COMMAND_ALLOWLIST))
        valid = isinstance(allowlist, list) and all(
            isinstance(x, str) and x and "/" not in x and "\\" not in x for x in allowlist
        )
        if not valid or (level == "restricted" and not allowlist):
            raise HarnessConfigError(
                "harness.ceiling.command_allowlist 必须是程序名列表（不含路径分隔符），"
                "命令级别为 restricted 时不能为空"
            )
        return cls(command_level=level, command_allowlist=tuple(allowlist))


class HarnessConfigError(ValueError):
    """harness 配置段不合法。"""


@dataclass
class HarnessConfig:
    protocol: str = "legacy"
    max_parallel: int = 2
    retry_limit: int = 1
    models: dict[str, Optional[str]] = field(
        default_factory=lambda: {tier: None for tier in TIERS}
    )
    command_allowlist: list[str] = field(
        default_factory=lambda: list(DEFAULT_COMMAND_ALLOWLIST)
    )
    ceiling: CeilingConfig = field(default_factory=CeilingConfig)

    @property
    def is_v2(self) -> bool:
        return self.protocol == "v2"

    @classmethod
    def from_dict(cls, raw: Optional[dict[str, Any]]) -> "HarnessConfig":
        raw = dict(raw or {})
        unknown = set(raw) - _KNOWN_KEYS
        if unknown:
            raise HarnessConfigError(f"harness 配置段有未知的键：{sorted(unknown)}")

        protocol = raw.get("protocol") or "legacy"
        if protocol not in VALID_PROTOCOLS:
            raise HarnessConfigError(
                f"harness.protocol 的取值 {protocol!r} 不合法，"
                f"合法取值为 {', '.join(VALID_PROTOCOLS)}"
            )

        max_parallel = _int(raw, "max_parallel", 2, minimum=1)
        retry_limit = _int(raw, "retry_limit", 1, minimum=0)

        models_raw = raw.get("models") or {}
        if not isinstance(models_raw, dict):
            raise HarnessConfigError("harness.models 必须是映射，键为 strong、small")
        bad_tiers = set(models_raw) - set(TIERS)
        if bad_tiers:
            raise HarnessConfigError(
                f"harness.models 只接受 strong、small，收到 {sorted(bad_tiers)}"
            )
        models: dict[str, Optional[str]] = {tier: None for tier in TIERS}
        for tier, value in models_raw.items():
            if value is not None and not isinstance(value, str):
                raise HarnessConfigError(f"harness.models.{tier} 必须是模型标识字符串")
            models[tier] = value or None

        allowlist_raw = raw.get("command_allowlist", list(DEFAULT_COMMAND_ALLOWLIST))
        valid_allowlist = isinstance(allowlist_raw, list) and all(
            isinstance(x, str) and x for x in allowlist_raw
        )
        if not valid_allowlist:
            raise HarnessConfigError("harness.command_allowlist 必须是非空字符串列表")

        return cls(
            protocol=protocol,
            max_parallel=max_parallel,
            retry_limit=retry_limit,
            models=models,
            command_allowlist=list(allowlist_raw),
            ceiling=CeilingConfig.from_dict(raw.get("ceiling")),
        )


def _int(raw: dict[str, Any], key: str, default: int, minimum: int) -> int:
    value = raw.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise HarnessConfigError(f"harness.{key} 必须是不小于 {minimum} 的整数，收到 {value!r}")
    return value
