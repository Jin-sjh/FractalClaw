"""enforce 模式下文件类工具的越界拒绝（access-control 规格）。"""

import inspect
import os
import subprocess
import sys

import pytest

from fractalclaw.common.governance import Authorization
from fractalclaw.tools.builtin import (
    EditTool,
    FindFilesTool,
    ReadTool,
    SearchTool,
    WriteChunkedTool,
    WriteTool,
)
from fractalclaw.tools.context import ToolContext
from fractalclaw.tools.manager import ToolConfig, ToolManager, ToolStatus


def _manager(workspace, audits, mode="enforce", with_callback=True):
    manager = ToolManager(ToolConfig(), workspace_path=str(workspace))
    for tool_cls in (ReadTool, WriteTool, EditTool, WriteChunkedTool, SearchTool, FindFilesTool):
        manager.register_tool(tool_cls())
    if with_callback:
        manager.set_audit_callback(audits.append)
    w = str(workspace)
    manager.set_authorization(Authorization(mode=mode, readable=(w,), writable=(w,)))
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


class TestEnforce:
    async def test_write_outside_denied(self, layout):
        workspace, _ = layout
        audits = []
        target = str(workspace) + "/../escaped.txt"
        call = await _manager(workspace, audits).execute(
            "write", {"file_path": target, "content": "x"}
        )
        assert call.status == ToolStatus.FAILED
        assert "工作区之外" in call.error
        assert not (workspace.parent / "escaped.txt").exists()
        denied = [a for a in audits if a["kind"] == "path_outside_workspace"]
        assert len(denied) == 1 and denied[0]["decision"] == "denied"

    async def test_read_absolute_outside_denied(self, layout):
        workspace, outside = layout
        call = await _manager(workspace, []).execute("read", {"file_path": str(outside / "o.txt")})
        assert call.status == ToolStatus.FAILED
        assert call.result is None or not call.result.output

    async def test_inside_works_without_events(self, layout):
        workspace, _ = layout
        audits = []
        call = await _manager(workspace, audits).execute("read", {"file_path": "notes.txt"})
        assert call.status == ToolStatus.SUCCESS
        assert audits == []

    async def test_denied_without_audit_callback(self, layout):
        workspace, outside = layout
        manager = _manager(workspace, [], with_callback=False)
        call = await manager.execute("read", {"file_path": str(outside / "o.txt")})
        assert call.status == ToolStatus.FAILED

    async def test_search_and_edit_outside_denied(self, layout):
        workspace, outside = layout
        manager = _manager(workspace, [])
        call = await manager.execute("search", {"pattern": "outside", "path": str(outside)})
        assert call.status == ToolStatus.FAILED
        call = await manager.execute(
            "edit",
            {"file_path": str(outside / "o.txt"), "old_string": "outside", "new_string": "x"},
        )
        assert call.status == ToolStatus.FAILED
        assert (outside / "o.txt").read_text(encoding="utf-8") == "outside"

    async def test_audit_mode_allows_and_marks_allowed(self, layout):
        workspace, outside = layout
        audits = []
        manager = _manager(workspace, audits, mode="audit")
        call = await manager.execute("read", {"file_path": str(outside / "o.txt")})
        assert call.status == ToolStatus.SUCCESS
        assert audits[0]["decision"] == "allowed"

    async def test_no_authorization_unaffected(self, layout):
        workspace, outside = layout
        manager = _manager(workspace, [])
        manager.set_authorization(None)
        call = await manager.execute("read", {"file_path": str(outside / "o.txt")})
        assert call.status == ToolStatus.SUCCESS

    async def test_external_context_still_denied(self, layout):
        workspace, outside = layout
        manager = _manager(workspace, [])
        external = ToolContext(
            session_id="s", message_id="m", agent_name="a", workspace_path=str(workspace)
        )
        call = await manager.execute(
            "read", {"file_path": str(outside / "o.txt")}, context=external
        )
        assert call.status == ToolStatus.FAILED


class TestEscapes:
    async def test_symlink_escape_denied(self, layout):
        workspace, outside = layout
        link = workspace / "link"
        try:
            os.symlink(outside, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("no symlink privilege")
        call = await _manager(workspace, []).execute("read", {"file_path": "link/o.txt"})
        assert call.status == ToolStatus.FAILED

    async def test_junction_escape_denied(self, layout):
        if os.name != "nt":
            pytest.skip("junctions are Windows-only")
        workspace, outside = layout
        link = workspace / "junc"
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            pytest.skip("cannot create junction")
        call = await _manager(workspace, []).execute("read", {"file_path": "junc/o.txt"})
        assert call.status == ToolStatus.FAILED


def test_every_type_tool_checks_paths():
    """v2 类型工具集里带文件路径的工具都经过 check_path，新增工具不能漏。"""
    from pathlib import Path

    from fractalclaw.orchestration.catalog import load_catalog
    from fractalclaw.tools.builtin import _BUILTIN_TOOLS

    catalog = load_catalog(Path(__file__).parent.parent / "configs" / "agent_types")
    used = {tool for t in catalog.types.values() for tool in t.tools}
    by_name = {cls.name: cls for cls in _BUILTIN_TOOLS}
    for name in used - {"bash"}:  # bash 的路径限制由受限命令执行负责
        source = inspect.getsource(sys.modules[by_name[name].__module__])
        assert "check_path" in source, f"工具 {name} 没有经过 check_path"


class TestReviewFixes:
    async def test_external_context_without_workspace_relative_path(self, layout):
        workspace, _ = layout
        manager = _manager(workspace, [])
        external = ToolContext(session_id="s", message_id="m", agent_name="a")
        call = await manager.execute(
            "write", {"file_path": "leak.txt", "content": "x"}, context=external
        )
        assert call.status == ToolStatus.SUCCESS
        assert (workspace / "leak.txt").exists()  # 落在授权的工作区，不是进程的当前目录
        assert not (os.getcwd() and os.path.exists(os.path.join(os.getcwd(), "leak.txt")))

    async def test_search_and_find_skip_junction_to_outside(self, layout):
        if os.name != "nt":
            pytest.skip("junctions are Windows-only")
        workspace, outside = layout
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(workspace / "junc"), str(outside)],
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            pytest.skip("cannot create junction")
        manager = _manager(workspace, [])
        found = await manager.execute("search", {"pattern": "outside", "path": "."})
        assert "o.txt" not in found.result.output
        listed = await manager.execute("find_files", {"pattern": "*.txt", "path": "."})
        assert "o.txt" not in listed.result.output
        assert "notes.txt" in listed.result.output

    async def test_search_skips_file_symlink_to_outside(self, layout):
        workspace, outside = layout
        try:
            os.symlink(outside / "o.txt", workspace / "link.txt")
        except (OSError, NotImplementedError):
            pytest.skip("no symlink privilege")
        found = await _manager(workspace, []).execute(
            "search", {"pattern": "outside", "path": "."}
        )
        assert "link.txt" not in found.result.output


class TestUnparsablePath:
    async def test_nul_byte_path_denied_with_audit(self, layout):
        workspace, _ = layout
        audits = []
        call = await _manager(workspace, audits).execute(
            "read", {"file_path": "bad\x00name.txt"}
        )
        assert call.status == ToolStatus.FAILED
        denied = [a for a in audits if a["kind"] == "path_outside_workspace"]
        assert len(denied) == 1 and denied[0]["decision"] == "denied"
