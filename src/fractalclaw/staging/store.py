"""暂存目录：每个 agent 一个 YAML 配置，同目录的 index.json 登记元数据。

清理只删配置文件，元数据保留（名称、调用次数、最后调用时间、清除时间）。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import yaml  # type: ignore[import-untyped]

INDEX_NAME = "index.json"
STATUS_STAGED = "staged"
STATUS_SUBMITTED = "submitted"
STATUS_APPROVED = "approved"
STATUS_CLEARED = "cleared"


@dataclass
class StagedEntry:
    id: str
    name: str
    description: str
    created_at: str
    status: str = STATUS_STAGED
    call_count: int = 0
    last_called_at: Optional[str] = None
    marks: list[dict[str, str]] = field(default_factory=list)
    cleared_at: Optional[str] = None
    content_hash: str = ""


def make_id(name: str, content: str) -> str:
    """名称的可读部分加内容哈希，保证唯一。"""
    slug = re.sub(r"[^0-9A-Za-z_\-]+", "-", name).strip("-").lower() or "agent"
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:8]
    return f"{slug}-{digest}"


class StagingStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    @property
    def index_path(self) -> Path:
        return self.root / INDEX_NAME

    def config_path(self, agent_id: str) -> Path:
        return self.root / f"{agent_id}.yaml"

    def _read_index(self) -> dict[str, dict[str, Any]]:
        if not self.index_path.exists():
            return {}
        data: dict[str, dict[str, Any]] = json.loads(self.index_path.read_text(encoding="utf-8"))
        return data

    def _write_index(self, data: dict[str, dict[str, Any]]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.index_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.index_path)

    def entries(self) -> list[StagedEntry]:
        return [StagedEntry(**item) for item in self._read_index().values()]

    def get(self, agent_id: str) -> StagedEntry:
        data = self._read_index()
        if agent_id not in data:
            raise KeyError(f"暂存中没有 {agent_id!r}")
        return StagedEntry(**data[agent_id])

    def _save(self, entry: StagedEntry) -> None:
        data = self._read_index()
        data[entry.id] = asdict(entry)
        self._write_index(data)

    def add(
        self,
        name: str,
        description: str,
        config: dict[str, Any],
        now: datetime,
    ) -> StagedEntry:
        content = yaml.safe_dump(config, allow_unicode=True, sort_keys=True)
        agent_id = make_id(name, content)
        data = self._read_index()
        self.root.mkdir(parents=True, exist_ok=True)
        if agent_id in data:
            existing = StagedEntry(**data[agent_id])
            if existing.status == STATUS_CLEARED:
                # 同内容再次生成：配置文件被清理过，恢复配置并回到暂存状态，元数据保留
                self.config_path(agent_id).write_text(content, encoding="utf-8")
                existing.status = STATUS_STAGED
                existing.cleared_at = None
                self._save(existing)
                return existing
            return existing
        self.config_path(agent_id).write_text(content, encoding="utf-8")
        entry = StagedEntry(
            id=agent_id,
            name=name,
            description=description,
            created_at=now.isoformat(),
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        )
        self._save(entry)
        return entry

    def read_config(self, agent_id: str) -> dict[str, Any]:
        entry = self.get(agent_id)
        if entry.status == STATUS_CLEARED:
            raise FileNotFoundError(f"{agent_id} 的配置已被清理，只保留元数据")
        config: dict[str, Any] = yaml.safe_load(
            self.config_path(agent_id).read_text(encoding="utf-8")
        )
        return config

    def record_call(self, agent_id: str, now: datetime) -> None:
        entry = self.get(agent_id)
        entry.call_count += 1
        entry.last_called_at = now.isoformat()
        self._save(entry)

    def update(self, entry: StagedEntry) -> None:
        self._save(entry)
