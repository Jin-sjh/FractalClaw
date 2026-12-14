from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from .models import MemoryEntry, MemoryType, MemoryScope
from .markdown_store import MarkdownStore
from .location import LEGACY_CONTENT_PATH, default_content_path
from .migration import migrate_global_memory


def default_base_path() -> Path:
    """没有配置 global_memory_path 时全局记忆的目录；默认在用户目录时从旧位置迁移。"""
    content = default_content_path()
    base = content / "memory"
    if content == LEGACY_CONTENT_PATH:
        return base
    return migrate_global_memory(LEGACY_CONTENT_PATH / "memory", base)


class GlobalMemoryStore(MarkdownStore):
    def __init__(self, content_path: Optional[Path] = None):
        if content_path is None:
            # 没有显式位置：默认位置在用户目录时先迁移（必须在 initialize() 建空目录之前）
            base_path = default_base_path()
        else:
            base_path = content_path / "memory"
        super().__init__(base_path)

    def _create_directory_structure(self) -> None:
        for d in [
            self.base_path / "semantic",
            self.base_path / "episodic",
            self.base_path / "episodic" / "daily",
            self.base_path / "episodic" / "sessions",
            self.base_path / "shared",
        ]:
            d.mkdir(parents=True, exist_ok=True)

    async def add_global_knowledge(
        self,
        title: str,
        content: str,
        memory_type: MemoryType = MemoryType.SEMANTIC,
        tags: Optional[list[str]] = None,
        source_agent_id: Optional[str] = None,
    ) -> MemoryEntry:
        entry = MemoryEntry(
            id=f"global_{datetime.now().strftime('%Y%m%d%H%M%S')}_{abs(hash(title)) % 10000:04d}",
            content=content,
            memory_type=memory_type,
            title=title,
            tags=tags or [],
            source_agent_id=source_agent_id,
            scope=MemoryScope.GLOBAL,
        )
        await self.store(entry)
        return entry

    async def search_global(self, query: str, limit: int = 10) -> list[MemoryEntry]:
        return await self.search(query, limit=limit)
