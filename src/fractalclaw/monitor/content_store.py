"""内容存储：每个步骤（模型调用、工具调用）的完整内容，脱敏后单独存放。

位置：<workspace_root>/.monitor/<task_id>/content/<span_id>.json。
事件的 content_ref 记相对于 .monitor 目录的路径，如 "<task_id>/content/<span_id>.json"。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from fractalclaw.common.redact import redact
from fractalclaw.common.run_context import RunContext


class ContentStore:
    """把一个步骤的完整内容脱敏后写成一个 JSON 文件。"""

    def __init__(self, trace_dir: Path):
        self.trace_dir = Path(trace_dir)
        self.content_dir = self.trace_dir / "content"

    @classmethod
    def for_run(cls, run_context: Optional[RunContext]) -> Optional["ContentStore"]:
        """运行没有追踪目录或关闭了内容存储时返回 None。"""
        if run_context is None or not run_context.trace_dir or not run_context.store_content:
            return None
        return cls(Path(run_context.trace_dir))

    def write(self, span_id: str, payload: dict[str, Any]) -> str:
        """写入并返回 content_ref。写入失败时抛出异常，由调用方计数。"""
        self.content_dir.mkdir(parents=True, exist_ok=True)
        path = self.content_dir / f"{span_id}.json"
        path.write_text(
            json.dumps(redact(payload), ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        return f"{self.trace_dir.name}/content/{span_id}.json"
