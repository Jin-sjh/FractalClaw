"""legacy 运行时的暂存钩子：把生成的配置写入暂存，并把暂存或类型的提示词、工具取出来用于子节点。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from .store import StagedEntry, StagingStore

# 暂存只保存可复用的内容，不含父子谱系等运行时字段；否则同一配置每次都会得到新哈希
PAYLOAD_KEYS = ("role", "description", "llm", "behavior", "system_prompt", "tools")
SOURCE_GENERATED = "generated"


class StagingError(ValueError):
    """暂存相关的规则拒绝，信息给操作人看。"""


def check_builtin_tools(tool_names: Iterable[str], builtin: set[str]) -> None:
    unknown = [name for name in tool_names if name not in builtin]
    if unknown:
        raise StagingError(
            "探索生成的 agent 只能使用内置工具，以下工具不是内置的："
            + ", ".join(unknown)
        )


def payload_from_config(config: dict[str, Any]) -> dict[str, Any]:
    return {key: config[key] for key in PAYLOAD_KEYS if key in config}


def stage_generated(
    store: StagingStore,
    config: dict[str, Any],
    description: str,
    now: datetime,
) -> StagedEntry:
    payload = payload_from_config(config)
    return store.add(str(config.get("name", "agent")), description, payload, now)


def type_hash(entry: StagedEntry) -> str:
    """每次运行记录的类型哈希：内容 SHA-256 的前 12 位。"""
    return entry.content_hash[:12]
