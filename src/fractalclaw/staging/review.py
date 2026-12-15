"""审核转正：待审核列表；批准后经类型目录的加载校验再写入（agent-staging 规格）。"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Optional

import yaml  # type: ignore[import-untyped]

from .store import STATUS_APPROVED, STATUS_SUBMITTED, StagedEntry, StagingStore

DEFAULT_TIER = "small"
DEFAULT_COMMAND_LEVEL = "restricted"
DEFAULT_ALLOWLIST = ("python",)


class ReviewError(ValueError):
    """审核被拒绝，信息给审核人看。"""


def pending(store: StagingStore) -> list[StagedEntry]:
    return [entry for entry in store.entries() if entry.status == STATUS_SUBMITTED]


def approve(
    store: StagingStore,
    agent_id: str,
    types_dir: Path,
    tier: Optional[str] = None,
    command_level: Optional[str] = None,
    allowlist: Optional[tuple[str, ...]] = None,
) -> Path:
    """批准一个待审核项并写入类型目录；未指定时取默认值；校验失败不落盘。"""
    from fractalclaw.orchestration.catalog import CatalogError, _load_type, builtin_tool_names

    try:
        entry = store.get(agent_id)
    except KeyError as exc:
        raise ReviewError(str(exc)) from exc
    if entry.status != STATUS_SUBMITTED:
        raise ReviewError(f"{agent_id} 不是待审核状态（当前为 {entry.status}），不能批准")

    payload = store.read_config(agent_id)
    raw: dict[str, Any] = {
        "id": agent_id,
        "version": 1,
        "protocol_version": 1,
        "description": entry.description,
        "prompt_template": payload.get("system_prompt", ""),
        "tools": _tool_names(payload.get("tools") or []),
        "tier": tier or DEFAULT_TIER,
        "command_level": command_level or DEFAULT_COMMAND_LEVEL,
        "command_allowlist": list(allowlist or DEFAULT_ALLOWLIST),
    }
    target = types_dir / f"{agent_id}.yaml"
    if target.exists():
        raise ReviewError(f"类型目录中已有 {agent_id}，不覆盖")

    types_dir.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(dir=types_dir, prefix=".review-"))
    try:
        candidate = scratch / f"{agent_id}.yaml"
        text = yaml.safe_dump(raw, allow_unicode=True, sort_keys=False)
        candidate.write_text(text, encoding="utf-8")
        try:
            _load_type(candidate, builtin_tool_names())
        except CatalogError as exc:
            raise ReviewError(f"类型校验未通过，未写入：{exc}") from exc
        os.replace(candidate, target)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    entry.status = STATUS_APPROVED
    store.update(entry)
    return target


def _tool_names(tools: list[Any]) -> list[str]:
    return [item["name"] if isinstance(item, dict) else str(item) for item in tools]
