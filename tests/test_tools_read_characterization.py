"""特征测试：工具系统的 read 工具与权限回调的现有行为。

记录当前实现的实际输出格式与错误处理，作为基线。
"""

from __future__ import annotations

import pytest

from fractalclaw.tools.base import ToolResult
from fractalclaw.tools.builtin.read import ReadParameters, ReadTool
from fractalclaw.tools.context import ToolContext
from fractalclaw.tools.permission import PermissionDeniedError, PermissionResult


def make_ctx(workspace) -> ToolContext:
    return ToolContext(
        session_id="session_test",
        message_id="message_test",
        agent_name="tester",
        workspace_path=str(workspace),
    )


async def run_read(ctx: ToolContext, **kwargs) -> ToolResult:
    return await ReadTool().execute(ReadParameters(**kwargs), ctx)


class TestReadToolOutput:
    async def test_reads_relative_path_against_workspace(self, tmp_path):
        (tmp_path / "a.txt").write_text("alpha\nbeta\n", encoding="utf-8")

        result = await run_read(make_ctx(tmp_path), file_path="a.txt")

        assert result.title == "a.txt"
        assert "alpha" in result.output
        assert "beta" in result.output
        assert result.metadata["total_lines"] == 3  # 末尾换行产生一个空行
        assert result.metadata["truncated"] is False

    async def test_output_has_line_numbers(self, tmp_path):
        (tmp_path / "b.txt").write_text("one\ntwo\n", encoding="utf-8")

        result = await run_read(make_ctx(tmp_path), file_path="b.txt")

        first_line = result.output.splitlines()[0]
        assert "→" in first_line
        assert first_line.strip().startswith("1")
        assert first_line.endswith("one")

    async def test_offset_and_limit_select_lines(self, tmp_path):
        (tmp_path / "c.txt").write_text("l1\nl2\nl3\nl4\n", encoding="utf-8")

        result = await run_read(make_ctx(tmp_path), file_path="c.txt", offset=2, limit=2)

        assert "l2" in result.output
        assert "l3" in result.output
        assert "l1" not in result.output
        assert "l4" not in result.output
        assert result.metadata["offset"] == 2
        assert result.metadata["lines_shown"] == 2
        assert result.metadata["truncated"] is True

    async def test_offset_beyond_end_returns_empty_output(self, tmp_path):
        (tmp_path / "d.txt").write_text("only\n", encoding="utf-8")

        result = await run_read(make_ctx(tmp_path), file_path="d.txt", offset=99)

        assert result.output == ""
        assert result.metadata["total_lines"] == 2

    async def test_missing_file_returns_error_result(self, tmp_path):
        result = await run_read(make_ctx(tmp_path), file_path="nope.txt")

        assert result.metadata["error"] is True
        assert "File not found" in result.metadata["error_message"]
        assert result.output.startswith("Error:")

    async def test_directory_returns_error_result(self, tmp_path):
        (tmp_path / "sub").mkdir()

        result = await run_read(make_ctx(tmp_path), file_path="sub")

        assert result.metadata["error"] is True
        assert "not a file" in result.metadata["error_message"]

    async def test_non_utf8_file_falls_back_to_latin1(self, tmp_path):
        (tmp_path / "e.bin").write_bytes("café\n".encode("latin-1"))

        result = await run_read(make_ctx(tmp_path), file_path="e.bin")

        assert "café" in result.output


class TestPermissionCallback:
    async def test_no_permission_setup_allows_read(self, tmp_path):
        (tmp_path / "f.txt").write_text("ok\n", encoding="utf-8")

        result = await run_read(make_ctx(tmp_path), file_path="f.txt")

        assert "ok" in result.output

    async def test_denied_callback_raises_before_reading(self, tmp_path):
        (tmp_path / "g.txt").write_text("secret\n", encoding="utf-8")
        ctx = make_ctx(tmp_path)
        ctx.set_permission_callback(
            lambda _req: PermissionResult(granted=False, reason="deny for test")
        )

        with pytest.raises(PermissionDeniedError):
            await run_read(ctx, file_path="g.txt")

    async def test_granted_callback_allows_read(self, tmp_path):
        (tmp_path / "h.txt").write_text("visible\n", encoding="utf-8")
        ctx = make_ctx(tmp_path)
        ctx.set_permission_callback(lambda _req: PermissionResult(granted=True))

        result = await run_read(ctx, file_path="h.txt")

        assert "visible" in result.output
