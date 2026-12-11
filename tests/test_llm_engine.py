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


import pytest

from fractalclaw.common.run_context import BudgetExceeded, BudgetLimits, RunCancelled, RunContext
from fractalclaw.llm.engine import LLMException


def _metered(script, stream=False, prices=None, limits=None):
    engine, provider = _engine(script, stream=stream)
    run = RunContext(run_id="r1", prices=prices or {}, limits=limits or BudgetLimits())
    calls = []
    engine.set_run_context(run, "node-1")
    engine.set_callbacks(on_call=calls.append)
    return engine, provider, run, calls


class TestCheckpoints:
    async def test_cancelled_run_does_not_call_provider(self):
        engine, provider, run, _ = _metered([text("x")])
        run.cancel_token.cancel()
        with pytest.raises(RunCancelled):
            await engine.chat("task")
        assert provider.call_count == 0

    async def test_exceeded_budget_does_not_call_provider(self):
        engine, provider, run, _ = _metered(
            [text("a", usage={"prompt_tokens": 50, "completion_tokens": 0, "total_tokens": 50}), text("b")],
            limits=BudgetLimits(max_tokens=10),
        )
        await engine.chat("task")
        with pytest.raises(BudgetExceeded):
            await engine.continue_chat()
        assert provider.call_count == 1

    async def test_without_run_context_behaves_as_before(self):
        engine, provider = _engine([text("x")])
        response = await engine.chat("task")
        assert response.content == "x"


class TestMetering:
    async def test_usage_is_recorded_and_reported(self):
        engine, _, run, calls = _metered(
            [text("hi", usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})],
            prices={"m": (0.01, 0.03)},
        )
        await engine.chat("task")

        usage = run.ledger.node("node-1")
        assert (usage.calls, usage.input_tokens, usage.output_tokens) == (1, 100, 20)
        assert usage.cost == pytest.approx(0.0016)
        call = calls[0]
        assert call["node_id"] == "node-1"
        assert call["model"] == "m"
        assert call["input_tokens"] == 100
        assert call["output_tokens"] == 20
        assert call["cost"] == pytest.approx(0.0016)
        assert call["duration"] >= 0
        assert call["success"] is True
        assert call["streamed"] is False
        assert call["usage_estimated"] is False
        assert call["messages"][-1]["content"] == "task"
        assert call["response"]["content"] == "hi"

    async def test_unknown_price_gives_none_cost(self):
        engine, _, run, calls = _metered([text("hi")])
        await engine.chat("task")
        assert calls[0]["cost"] is None
        assert run.ledger.totals().unknown_cost_calls == 1

    async def test_streaming_without_usage_is_estimated(self):
        engine, _, run, calls = _metered([text("streamed answer")], stream=True)
        await engine.chat("a task of some length")
        call = calls[0]
        assert call["streamed"] is True
        assert call["usage_estimated"] is True
        assert call["input_tokens"] > 0
        assert call["output_tokens"] > 0
        assert run.ledger.node("node-1").calls == 1

    async def test_failed_call_is_reported(self):
        engine, _, _, calls = _metered([RuntimeError("401 unauthorized")])
        with pytest.raises(LLMException):
            await engine.chat("task")
        assert calls[0]["success"] is False
        assert calls[0]["error_type"] == "auth_error"


class _FakeChunk:
    def __init__(self, content=None, usage=None):
        delta = type("Delta", (), {"content": content})()
        self.choices = [type("Choice", (), {"delta": delta})()] if content is not None else []
        self.usage = usage


class _FakeStream:
    def __init__(self, chunks):
        self._chunks = chunks

    def __aiter__(self):
        self._it = iter(self._chunks)
        return self

    async def __anext__(self):
        try:
            return next(self._it)
        except StopIteration:
            raise StopAsyncIteration


class _FakeCompletions:
    def __init__(self, reject_stream_options=False):
        self.kwargs_seen = []
        self.reject_stream_options = reject_stream_options

    async def create(self, **kwargs):
        self.kwargs_seen.append(kwargs)
        if self.reject_stream_options and "stream_options" in kwargs:
            raise RuntimeError("400 unknown parameter: stream_options")
        usage = type("U", (), {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10})()
        return _FakeStream([_FakeChunk("he"), _FakeChunk("llo"), _FakeChunk(usage=usage)])


def _openai_provider(completions):
    from fractalclaw.llm.engine import OpenAICompatibleProvider

    # 绕过构造函数：只测 stream 的用量处理，不建立真实的客户端
    provider = OpenAICompatibleProvider.__new__(OpenAICompatibleProvider)
    provider._default_model = "m"
    provider._client = type("C", (), {"chat": type("Ch", (), {"completions": completions})()})()
    return provider


class TestOpenAIStreamingUsage:
    async def test_stream_reports_provider_usage(self):
        completions = _FakeCompletions()
        engine = LLMEngine(LLMConfig(model="m", stream=True, max_retries=0), provider=_openai_provider(completions))
        run = RunContext(run_id="r1")
        calls = []
        engine.set_run_context(run, "n")
        engine.set_callbacks(on_call=calls.append)

        response = await engine.chat("task")

        assert response.content == "hello"
        assert completions.kwargs_seen[0]["stream_options"] == {"include_usage": True}
        assert calls[0]["input_tokens"] == 7
        assert calls[0]["output_tokens"] == 3
        assert calls[0]["usage_estimated"] is False
        assert response.usage["prompt_tokens"] == 7

    async def test_stream_options_rejected_falls_back(self):
        completions = _FakeCompletions(reject_stream_options=True)
        engine = LLMEngine(LLMConfig(model="m", stream=True, max_retries=0), provider=_openai_provider(completions))
        response = await engine.chat("task")
        assert response.content == "hello"
        assert "stream_options" not in completions.kwargs_seen[-1]


class TestOpenAIProviderConstruction:
    """I-001：在安装的 openai 版本下能构造真实提供方（不发起请求）。"""

    def test_provider_can_be_constructed(self):
        from fractalclaw.llm.engine import OpenAICompatibleProvider

        provider = OpenAICompatibleProvider(api_key="test", base_url="http://localhost:1", model="m")
        timeout = provider._client.timeout
        assert timeout.connect == 30.0
        assert timeout.read == 600.0


class _FlakyStreamProvider(ScriptedProvider):
    """第一次流式调用先发出部分分块再断开，之后正常发出完整回复。"""

    def __init__(self, partial, full):
        super().__init__([])
        self.partial = partial
        self.full = full
        self.attempts = 0

    async def stream(self, messages, config, tools=None):
        self.attempts += 1
        if self.attempts == 1:
            for chunk in self.partial:
                yield chunk
            raise ConnectionError("connection reset mid-stream")
        for chunk in self.full:
            yield chunk


class TestStreamRetry:
    async def test_retry_discards_partial_chunks(self):
        provider = _FlakyStreamProvider(["Hel", "lo wo"], ["Hello ", "world"])
        engine = LLMEngine(LLMConfig(model="m", stream=True, max_retries=1, retry_delay=0), provider=provider)

        response = await engine.chat("task")

        assert provider.attempts == 2
        assert response.content == "Hello world"
        assert engine.get_context()[-1].content == "Hello world"


class _Chunk:
    def __init__(self, content):
        self.usage = None
        delta = type("Delta", (), {"content": content})()
        self.choices = [type("Choice", (), {"delta": delta})()]


class _RateLimitedStreamClient:
    """第一次流式请求吐出部分内容后报 429，第二次完整返回。"""

    def __init__(self):
        self.requests = 0
        self.chat = type("Chat", (), {"completions": self})()

    async def create(self, **kwargs):
        self.requests += 1
        first = self.requests == 1

        async def gen():
            if first:
                yield _Chunk("Hel")
                raise RuntimeError("429 rate limit exceeded")
            yield _Chunk("Hello")

        return gen()


class TestProviderStreamRetry:
    async def test_does_not_retry_after_content_was_yielded(self):
        from fractalclaw.llm.engine import OpenAICompatibleProvider

        provider = OpenAICompatibleProvider(api_key="sk-test", base_url="http://localhost:1")
        client = _RateLimitedStreamClient()
        provider._client = client
        received = []

        try:
            async for piece in provider.stream([], LLMConfig(model="m", max_retries=2, retry_delay=0)):
                received.append(piece)
        except RuntimeError:
            pass

        # 已经交出的内容收不回来：重试会把整段再吐一次，拼成 "HelHello"
        assert "".join(received) == "Hel"
        assert client.requests == 1

    async def test_engine_retry_returns_clean_content(self):
        from fractalclaw.llm.engine import OpenAICompatibleProvider

        provider = OpenAICompatibleProvider(api_key="sk-test", base_url="http://localhost:1")
        provider._client = _RateLimitedStreamClient()
        engine = LLMEngine(LLMConfig(model="m", stream=True, max_retries=1, retry_delay=0), provider=provider)

        response = await engine.chat("task")

        assert response.content == "Hello"


class TestRetryAndUsage:
    async def test_cancel_during_retry_wait_stops_next_attempt(self):
        import pytest

        from fractalclaw.common.run_context import RunCancelled, RunContext

        run = RunContext(run_id="r")

        class _CancelThenFail(ScriptedProvider):
            async def complete(self, messages, config, tools=None):
                run.cancel_token.cancel()
                return await super().complete(messages, config, tools)

        provider = _CancelThenFail([RuntimeError("503 network error"), text("late")])
        engine = LLMEngine(LLMConfig(model="m", stream=False, max_retries=2, retry_delay=0), provider=provider)
        engine.set_run_context(run, "n")
        # 第一次调用前运行尚未取消；调用中途被取消，随后的重试不应发出
        with pytest.raises(RunCancelled):
            await engine.chat("task")
        assert provider.call_count == 1

    async def test_zero_usage_is_estimated(self):
        records = []
        provider = ScriptedProvider(
            [text("a reasonably long answer", usage={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0})]
        )
        engine = LLMEngine(LLMConfig(model="m", stream=False, max_retries=0), provider=provider)
        engine.set_callbacks(on_call=records.append)

        await engine.chat("some task text")

        assert records[0]["input_tokens"] > 0 and records[0]["output_tokens"] > 0
        assert records[0]["usage_estimated"] is True
