"""路径越界与密钥继承的审计（access-control 规格）。"""

from pathlib import Path

import pytest

from fractalclaw.tools.builtin import (
    EditTool,
    FindFilesTool,
    ListDirectoryTool,
    ReadTool,
    SearchTool,
    WriteChunkedTool,
    WriteTool,
)
from fractalclaw.tools.manager import ToolConfig, ToolManager, ToolStatus


def _manager(workspace, audits):
    manager = ToolManager(ToolConfig(), workspace_path=str(workspace))
    for tool_cls in (ReadTool, WriteTool, EditTool, WriteChunkedTool, SearchTool, FindFilesTool, ListDirectoryTool):
        manager.register_tool(tool_cls())
    manager.set_audit_callback(audits.append)
    return manager


@pytest.fixture
def layout(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "notes.txt").write_text("inside", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "o.txt").write_text("outside", encoding="utf-8")
    return workspace, outside


class TestPathResolution:
    async def test_relative_write_goes_into_workspace(self, layout):
        workspace, _ = layout
        audits = []
        call = await _manager(workspace, audits).execute("write", {"file_path": "a/b.txt", "content": "x"})
        assert call.status == ToolStatus.SUCCESS
        assert (workspace / "a" / "b.txt").read_text(encoding="utf-8") == "x"
        assert audits == []

    async def test_absolute_path_outside_is_still_read(self, layout):
        workspace, outside = layout
        audits = []
        call = await _manager(workspace, audits).execute("read", {"file_path": str(outside / "o.txt")})
        assert call.status == ToolStatus.SUCCESS
        assert "outside" in call.result.output


class TestPathAudit:
    async def test_write_outside_is_audited_but_performed(self, layout):
        workspace, _ = layout
        audits = []
        target = str(workspace) + "/../escaped.txt"
        call = await _manager(workspace, audits).execute("write", {"file_path": target, "content": "x"})

        assert call.status == ToolStatus.SUCCESS
        assert (workspace.parent / "escaped.txt").exists()
        assert len(audits) == 1
        audit = audits[0]
        assert audit["kind"] == "path_outside_workspace"
        assert audit["tool"] == "write"
        assert audit["access"] == "write"
        assert audit["path"] == target
        assert Path(audit["resolved"]) == (workspace.parent / "escaped.txt").resolve()

    async def test_inside_access_is_not_audited(self, layout):
        workspace, _ = layout
        audits = []
        await _manager(workspace, audits).execute("read", {"file_path": "notes.txt"})
        assert audits == []

    @pytest.mark.parametrize(
        "tool,args,access",
        [
            ("read", {"file_path": "{o}/o.txt"}, "read"),
            ("edit", {"file_path": "{o}/o.txt", "old_content": "outside", "new_content": "changed"}, "write"),
            ("write_chunked", {"file_path": "{o}/c.txt", "content": "x", "chunk_index": 0, "total_chunks": 1}, "write"),
            ("search", {"pattern": "outside", "path": "{o}"}, "read"),
            ("find_files", {"pattern": "*.txt", "path": "{o}"}, "read"),
            ("list_directory", {"path": "{o}"}, "read"),
        ],
    )
    async def test_every_file_tool_audits_outside_paths(self, layout, tool, args, access):
        workspace, outside = layout
        audits = []
        filled = {k: v.replace("{o}", str(outside)) if isinstance(v, str) else v for k, v in args.items()}
        await _manager(workspace, audits).execute(tool, filled)
        assert [a["tool"] for a in audits] == [tool]
        assert audits[0]["access"] == access

    async def test_no_workspace_means_no_judgement(self, layout):
        _, outside = layout
        audits = []
        manager = ToolManager(ToolConfig())
        manager.register_tool(ReadTool())
        manager.set_audit_callback(audits.append)
        await manager.execute("read", {"file_path": str(outside / "o.txt")})
        assert audits == []


class TestSecretInheritanceAudit:
    def _bash_manager(self, tmp_path, audits, run=None):
        from fractalclaw.tools.builtin.bash import BashTool

        manager = ToolManager(ToolConfig(), workspace_path=str(tmp_path))
        manager.register_tool(BashTool())
        manager.set_audit_callback(audits.append)
        if run is not None:
            manager.set_run_context(run, "n")
        return manager

    async def test_secret_env_audited_once_without_value(self, tmp_path, monkeypatch):
        import sys

        from fractalclaw.common.run_context import RunContext

        secret = "sk-test-value-1234567890"
        monkeypatch.setenv("OPENAI_API_KEY", secret)
        audits = []
        manager = self._bash_manager(tmp_path, audits, RunContext(run_id="r"))
        command = f'"{sys.executable}" -c "import os; print(os.environ[\'OPENAI_API_KEY\'])"'

        first = await manager.execute("bash", {"command": command})
        await manager.execute("bash", {"command": command})

        assert secret in first.result.output
        secret_audits = [a for a in audits if a["kind"] == "secret_env_inherited"]
        assert len(secret_audits) == 1
        assert "OPENAI_API_KEY" in secret_audits[0]["names"]
        assert secret not in repr(secret_audits[0])

    async def test_without_run_context_once_per_manager(self, tmp_path, monkeypatch):
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test-value-1234567890")
        audits = []
        manager = self._bash_manager(tmp_path, audits)
        await manager.execute("bash", {"command": "echo hi"})
        await manager.execute("bash", {"command": "echo hi"})
        assert len([a for a in audits if a["kind"] == "secret_env_inherited"]) == 1

    async def test_no_secret_env_no_audit(self, tmp_path, monkeypatch):
        import os

        from fractalclaw.common.redact import is_secret_name

        for name in list(os.environ):
            if is_secret_name(name):
                monkeypatch.delenv(name)
        audits = []
        manager = self._bash_manager(tmp_path, audits)
        await manager.execute("bash", {"command": "echo hi"})
        assert [a for a in audits if a["kind"] == "secret_env_inherited"] == []
