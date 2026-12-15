"""规划者看到的索引：名称、一句话描述、来源（内置、已转正、暂存）。只列名称，不含提示词。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .store import STATUS_STAGED, STATUS_SUBMITTED, StagingStore

SOURCE_BUILTIN = "builtin"
SOURCE_PROMOTED = "promoted"
SOURCE_STAGED = "staged"
BUILTIN_TYPE_IDS = frozenset({"code_write", "code_modify", "research", "generic"})
MAX_INDEX_ITEMS = 50


@dataclass(frozen=True)
class IndexItem:
    id: str
    description: str
    source: str


def one_line(text: str, limit: int = 60) -> str:
    """把任务描述压成一行，供索引和描述使用。"""
    first = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
    return first if len(first) <= limit else first[: limit - 1] + "…"


def build_index(config_dir: Path, store: Optional[StagingStore]) -> list[IndexItem]:
    """内置与已转正类型（来自 v2 类型目录）加上暂存中未清除的 agent，最多 MAX_INDEX_ITEMS 项。"""
    items: list[IndexItem] = []
    types_dir = Path(config_dir) / "agent_types"
    if any(types_dir.glob("*.yaml")):
        from fractalclaw.orchestration.catalog import load_catalog

        for agent_type in load_catalog(types_dir).types.values():
            source = SOURCE_BUILTIN if agent_type.id in BUILTIN_TYPE_IDS else SOURCE_PROMOTED
            items.append(IndexItem(agent_type.id, agent_type.description, source))
    if store is not None:
        # 暂存项按最近调用（没有调用则按创建时间）倒序，超过上限时保留最近的
        staged = [e for e in store.entries() if e.status in (STATUS_STAGED, STATUS_SUBMITTED)]
        staged.sort(key=lambda e: e.last_called_at or e.created_at, reverse=True)
        items.extend(IndexItem(e.id, e.description, SOURCE_STAGED) for e in staged)
    return items[:MAX_INDEX_ITEMS]


def render_index(items: list[IndexItem]) -> str:
    """索引块的文本：每项一行。"""
    if not items:
        return "（当前没有可选用的已有 agent）"
    return "\n".join(f"- {item.id}: {item.description} [{item.source}]" for item in items)
