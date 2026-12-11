"""特征测试：memory 模块中可在临时目录内独立运行的部分。

只测试 MarkdownStore 与 SessionManager。MemoryManager.initialize 会把全局记忆写入
包目录（GlobalMemoryStore 的默认路径），测试中不调用它，避免污染仓库。
"""

from __future__ import annotations

from fractalclaw.memory.markdown_store import MarkdownStore
from fractalclaw.memory.models import MemoryEntry, MemoryType
from fractalclaw.memory.session import SessionManager


class TestMarkdownStore:
    async def test_initialize_creates_directory_structure(self, tmp_path):
        store = MarkdownStore(tmp_path / "memory")

        await store.initialize()

        base = tmp_path / "memory"
        assert (base / "semantic").is_dir()
        assert (base / "episodic" / "sessions").is_dir()
        assert (base / "shared" / "from_children").is_dir()

    async def test_store_then_retrieve_round_trip(self, tmp_path):
        store = MarkdownStore(tmp_path / "memory")
        await store.initialize()
        entry = MemoryEntry(
            id="mem_001",
            content="the build uses hatchling",
            memory_type=MemoryType.SEMANTIC,
            title="build tool",
        )

        stored_id = await store.store(entry)
        loaded = await store.retrieve(stored_id)

        assert stored_id == "mem_001"
        assert loaded is not None
        assert loaded.content == "the build uses hatchling"
        assert loaded.memory_type == MemoryType.SEMANTIC

    async def test_retrieve_unknown_id_returns_none(self, tmp_path):
        store = MarkdownStore(tmp_path / "memory")
        await store.initialize()

        assert await store.retrieve("does_not_exist") is None

    async def test_search_finds_stored_entry_by_content(self, tmp_path):
        store = MarkdownStore(tmp_path / "memory")
        await store.initialize()
        await store.store(
            MemoryEntry(
                id="mem_010",
                content="wave based parallel execution",
                memory_type=MemoryType.SEMANTIC,
                title="execution",
            )
        )

        hits = await store.search("parallel", MemoryType.SEMANTIC, limit=5)

        assert any(e.id == "mem_010" for e in hits)

    async def test_delete_removes_entry(self, tmp_path):
        store = MarkdownStore(tmp_path / "memory")
        await store.initialize()
        await store.store(
            MemoryEntry(id="mem_020", content="to be removed", memory_type=MemoryType.SEMANTIC)
        )

        assert await store.delete("mem_020") is True
        assert await store.retrieve("mem_020") is None


class TestSessionManager:
    def test_start_writes_header_file_under_episodic_sessions(self, tmp_path):
        manager = SessionManager(tmp_path, agent_id="agent01", agent_name="Root")

        manager.start(task="写一个函数")

        session_file = manager._session_file
        assert session_file is not None
        assert session_file.exists()
        assert "episodic" in session_file.parts
        assert "sessions" in session_file.parts
        text = session_file.read_text(encoding="utf-8")
        assert "agent_id: agent01" in text
        assert "agent_name: Root" in text
        assert "**任务**: 写一个函数" in text

    def test_add_message_appends_block_to_file(self, tmp_path):
        manager = SessionManager(tmp_path, agent_id="agent02", agent_name="Worker")
        manager.start()

        manager.add_message("user", "你好")

        text = manager._session_file.read_text(encoding="utf-8")
        assert "User" in text
        assert "你好" in text

    def test_add_tool_call_records_tool_name_and_args(self, tmp_path):
        manager = SessionManager(tmp_path, agent_id="agent03", agent_name="Worker")
        manager.start()

        manager.add_tool_call("read", {"file_path": "a.txt"}, "content")

        text = manager._session_file.read_text(encoding="utf-8")
        assert "`read`" in text
        assert '"file_path": "a.txt"' in text

    def test_finish_appends_footer_and_returns_summary(self, tmp_path):
        manager = SessionManager(tmp_path, agent_id="agent04", agent_name="Root")
        manager.start(task="t")

        summary = manager.finish(result_summary="done", result_status="success")

        text = manager._session_file.read_text(encoding="utf-8")
        assert "**结束时间**" in text
        assert "## 执行摘要" in text
        assert "done" in text
        assert summary["result_status"] == "success"
        assert summary["session_id"] == "agent04"
        assert summary["session_file_path"].startswith("memory")

    def test_messages_before_start_are_not_written(self, tmp_path):
        manager = SessionManager(tmp_path, agent_id="agent05", agent_name="Root")

        manager.add_message("user", "early")  # 尚未 start，没有文件

        assert manager._session_file is None
        assert manager._messages[0].content == "early"

    def test_finish_without_start_returns_empty_dict(self, tmp_path):
        manager = SessionManager(tmp_path, agent_id="agent06", agent_name="Root")

        assert manager.finish() == {}


class TestGlobalMemoryPath:
    async def test_configured_path_is_used(self, tmp_path):
        # 实验要求每次运行用各自的全局记忆目录，不读写包内共享的 content/memory
        from fractalclaw.memory.manager import MemoryManager
        from fractalclaw.memory.models import MemoryConfig

        manager = MemoryManager(
            MemoryConfig(
                enable_persistence=False,
                enable_session_save=False,
                enable_daily_log=False,
                enable_working_memory=False,
                global_memory_path=str(tmp_path / "isolated"),
            )
        )
        await manager.initialize()

        assert manager._global_store.base_path == tmp_path / "isolated" / "memory"
