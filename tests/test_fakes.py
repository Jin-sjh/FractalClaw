"""测试替身自身的冒烟测试。"""

import pytest

from fractalclaw.llm.engine import LLMConfig, LLMEngine, MessageRole
from fractalclaw.tools.manager import ToolManager, ToolStatus

from tests.fakes import ScriptExhausted, ScriptedProvider, make_fake_tool, text, tool_call


async def test_scripted_provider_returns_in_order_and_records_messages():
    provider = ScriptedProvider([tool_call("fake", {"value": "x"}), text("done")])
    engine = LLMEngine(LLMConfig(model="m", stream=False), provider=provider)

    first = await engine.chat("hello", tools=[{"type": "function"}])
    second = await engine.chat("again")

    assert first.tool_calls[0]["function"]["name"] == "fake"
    assert second.content == "done"
    assert provider.call_count == 2
    assert provider.calls[0][-1].role == MessageRole.USER
    assert provider.calls[0][-1].content == "hello"


async def test_scripted_provider_raises_when_exhausted():
    provider = ScriptedProvider([])
    engine = LLMEngine(LLMConfig(model="m", stream=False, max_retries=0), provider=provider)
    with pytest.raises(Exception) as excinfo:
        await engine.chat("hello")
    assert "脚本已用完" in str(excinfo.value)
    assert isinstance(excinfo.value.__cause__, ScriptExhausted)


async def test_fake_tool_runs_through_tool_manager():
    tool = make_fake_tool("fake", output="hi")
    manager = ToolManager()
    manager.register_tool(tool)

    call = await manager.execute("fake", {"value": "x"})

    assert call.status == ToolStatus.SUCCESS
    assert call.result.output == "hi"
    assert tool.calls[0].value == "x"


async def test_fake_tool_can_raise():
    tool = make_fake_tool("boom", raises=RuntimeError("kaboom"))
    manager = ToolManager()
    manager.register_tool(tool)

    call = await manager.execute("boom", {})

    assert call.status == ToolStatus.FAILED
    assert "kaboom" in call.error


async def test_scripted_provider_records_config_per_call():
    provider = ScriptedProvider([text("a"), text("b")])
    plain = LLMEngine(LLMConfig(model="m1", stream=False), provider=provider)
    json_mode = LLMEngine(
        LLMConfig(model="m2", stream=True, response_format={"type": "json_object"}),
        provider=provider,
    )

    await plain.chat("one")
    await json_mode.chat("two")

    assert [c.model for c in provider.configs_seen] == ["m1", "m2"]
    assert provider.configs_seen[0].response_format is None
    assert provider.configs_seen[1].response_format == {"type": "json_object"}
