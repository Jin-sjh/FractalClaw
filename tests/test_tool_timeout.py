"""工具的统一超时（tool-contract 规格）。"""

import time

import pytest

from fractalclaw.llm.engine import LLMConfig
from fractalclaw.tools.base import ToolNotFoundError
from fractalclaw.tools.builtin import _BUILTIN_TOOLS as BUILTIN_TOOLS
from fractalclaw.tools.builtin.bash import BashParameters, BashTool
from fractalclaw.tools.builtin.llm_generate import LLMGenerateTool
from fractalclaw.tools.manager import ToolConfig, ToolManager, ToolStatus

from tests.fakes import make_fake_tool


def _manager(*tools, default_timeout=30.0):
    manager = ToolManager(ToolConfig(default_timeout=default_timeout))
    for tool in tools:
        manager.register_tool(tool)
    return manager


class TestExistingBehavior:
    async def test_unknown_tool_raises(self):
        with pytest.raises(ToolNotFoundError):
            await _manager().execute("nope", {})

    async def test_tool_exception_returns_failed_record(self):
        manager = _manager(make_fake_tool("boom", raises=RuntimeError("kaboom")))
        call = await manager.execute("boom", {})
        assert call.status == ToolStatus.FAILED
        assert call.error == "kaboom"


class TestTimeout:
    async def test_declared_timeout(self):
        manager = _manager(make_fake_tool("slow", duration=1.0, timeout=0.2))
        started = time.monotonic()
        call = await manager.execute("slow", {})
        elapsed = time.monotonic() - started

        assert elapsed < 0.8
        assert call.status == ToolStatus.TIMEOUT
        assert "超时" in call.result.output
        assert "0.2" in call.result.output

    async def test_default_timeout_when_not_declared(self):
        manager = _manager(make_fake_tool("slow", duration=1.0), default_timeout=0.2)
        started = time.monotonic()
        call = await manager.execute("slow", {})
        assert time.monotonic() - started < 0.8
        assert call.status == ToolStatus.TIMEOUT

    async def test_fast_tool_is_not_affected(self):
        manager = _manager(make_fake_tool("fast", output="ok", timeout=5))
        call = await manager.execute("fast", {})
        assert call.status == ToolStatus.SUCCESS
        assert call.result.output == "ok"


class TestBuiltinTimeouts:
    def test_bash_timeout_covers_command_timeout(self):
        tool = BashTool()
        assert tool.get_timeout(BashParameters(command="x", timeout=150)) >= 150
        assert tool.get_timeout(BashParameters(command="x")) >= 120

    def test_llm_generate_covers_model_retries(self):
        config = LLMConfig()
        assert LLMGenerateTool().get_timeout(None) >= config.timeout * (config.max_retries + 1)

    def test_every_builtin_tool_has_positive_timeout(self):
        default = ToolConfig(default_timeout=30.0).default_timeout
        for tool_cls in BUILTIN_TOOLS:
            tool = tool_cls()
            declared = tool.get_timeout(None) if tool_cls is not BashTool else tool.get_timeout(
                BashParameters(command="x")
            )
            effective = declared if declared is not None else default
            assert effective > 0, tool.name
