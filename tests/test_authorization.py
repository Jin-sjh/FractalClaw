import pytest

from fractalclaw.common.governance import Authorization
from fractalclaw.tools.context import ToolContext, ToolContextBuilder
from fractalclaw.tools.manager import ToolManager


def _auth(tmp_path, mode="enforce"):
    w = str(tmp_path)
    return Authorization(mode=mode, readable=(w,), writable=(w,))


def test_builder_carries_authorization(tmp_path):
    a = _auth(tmp_path)
    builder = ToolContextBuilder().session_id("s").workspace_path(str(tmp_path))
    ctx = builder.authorization(a).scrub_env(True).build()
    assert ctx.authorization is a and ctx.scrub_env is True


def test_child_context_keeps_authorization(tmp_path):
    a = _auth(tmp_path)
    ctx = ToolContext(
        session_id="s", message_id="m", agent_name="a", authorization=a, scrub_env=True
    )
    child = ctx.create_child_context("c1")
    assert child.authorization is a and child.scrub_env is True


def test_manager_create_context_has_authorization(tmp_path):
    m = ToolManager(workspace_path=str(tmp_path))
    a = _auth(tmp_path)
    m.set_authorization(a)
    m.scrub_env = True
    ctx = m._create_context("c1")
    assert ctx.authorization is a and ctx.scrub_env is True


@pytest.mark.asyncio
async def test_external_context_cannot_bypass(tmp_path):
    from fractalclaw.tools.builtin import WriteTool

    m = ToolManager(workspace_path=str(tmp_path))
    m.register_tool(WriteTool())
    m.set_authorization(_auth(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()
    outside = tmp_path / "outside.txt"
    external = ToolContext(
        session_id="s", message_id="m", agent_name="a", workspace_path=str(tmp_path)
    )
    call = await m.execute("write", {"file_path": str(outside), "content": "x"}, context=external)
    assert not outside.exists()
    assert call.status.value != "success"
