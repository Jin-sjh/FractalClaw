"""LLMEngine 的续接调用与计量。"""

from fractalclaw.llm.engine import LLMConfig, LLMEngine, MessageRole

from tests.fakes import ScriptedProvider, text, tool_call

TOOLS = [{"type": "function", "function": {"name": "fake", "parameters": {}}}]


def _engine(script, stream=False):
    provider = ScriptedProvider(script)
    engine = LLMEngine(LLMConfig(model="m", stream=stream, max_retries=0), provider=provider)
    return engine, provider


class TestContinueChat:
    async def test_sends_existing_history_without_new_user_message(self):
        engine, provider = _engine([tool_call("fake", {}), text("done")])
        await engine.chat("task", tools=TOOLS)
        engine.add_tool_result("call_0_fake", "fake", "result text")

        response = await engine.continue_chat(tools=TOOLS)

        assert response.content == "done"
        sent = provider.calls[1]
        assert [m.role for m in sent] == [MessageRole.USER, MessageRole.ASSISTANT, MessageRole.TOOL]
        assert sum(1 for m in sent if m.role == MessageRole.USER) == 1

    async def test_reply_is_appended_to_history(self):
        engine, _ = _engine([text("first"), text("second")])
        await engine.chat("task")
        await engine.continue_chat()
        context = engine.get_context()
        assert context[-1].role == MessageRole.ASSISTANT
        assert context[-1].content == "second"

    async def test_tools_are_passed_through(self):
        engine, provider = _engine([text("a"), text("b")])
        await engine.chat("task", tools=TOOLS)
        await engine.continue_chat(tools=TOOLS)
        assert provider.tools_seen[1] == TOOLS

    async def test_without_tools_streams_when_configured(self):
        engine, provider = _engine([text("a"), text("streamed")], stream=True)
        await engine.chat("task")
        response = await engine.continue_chat()
        assert response.content == "streamed"
        assert provider.call_count == 2

    async def test_includes_system_prompt(self):
        engine, provider = _engine([text("a"), text("b")])
        engine.set_system_prompt("sys")
        await engine.chat("task")
        await engine.continue_chat()
        assert provider.calls[1][0].role == MessageRole.SYSTEM
