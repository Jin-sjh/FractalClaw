"""staging 配置段：探索生成的 agent 是否暂存、并允许规划者按名称选用（默认关闭）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

_KNOWN = {"enabled"}


class StagingConfigError(ValueError):
    """staging 配置段不合法。"""


@dataclass(frozen=True)
class StagingConfig:
    enabled: bool = False

    @classmethod
    def from_dict(cls, raw: Optional[dict[str, Any]]) -> "StagingConfig":
        raw = dict(raw or {})
        unknown = set(raw) - _KNOWN
        if unknown:
            raise StagingConfigError(f"staging 配置段有未知的键：{sorted(unknown)}")
        value = raw.get("enabled", False)
        if not isinstance(value, bool):
            raise StagingConfigError(f"staging.enabled 必须是布尔值，收到 {value!r}")
        return cls(enabled=value)
