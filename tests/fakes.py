"""测试替身：脚本化的模型提供方和可配置的假工具。

不依赖真实模型和网络。用法见 tests/test_fakes.py。
"""

from __future__ import annotations

import asyncio
import copy
import json
from typing import Any, AsyncIterator, Optional

from pydantic import Field

from fractalclaw.llm.engine import LLMConfig, LLMProvider, LLMResponse, Message
from fractalclaw.tools.base import BaseTool, ToolParameters, ToolResult


class ScriptExhausted(AssertionError):
    """脚本化提供方的预设回复已经用完。"""


def text(content: str, usage: Optional[dict[str, int]] = None) -> LLMResponse:
    """一条不含工具调用的文本回复。"""
    return LLMResponse(
        content=content,
        model="scripted",
        usage=usage if usage is not None else {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        finish_reason="stop",
    )


def tool_call(
    name: str,
    arguments: Any = None,
    call_id: Optional[str] = None,
    usage: Optional[dict[str, int]] = None,
) -> LLMResponse:
    """一条要求单个工具调用的回复。arguments 为字符串时原样传出（用于构造非法 JSON）。"""
    return tool_calls([(name, arguments, call_id)], usage=usage)


def tool_calls(
    calls: list[tuple[str, Any, Optional[str]]],
    usage: Optional[dict[str, int]] = None,
) -> LLMResponse:
    """一条要求多个工具调用的回复。"""
    payload = []
    for index, (name, arguments, call_id) in enumerate(calls):
        args = arguments if isinstance(arguments, str) else json.dumps(arguments or {}, ensure_ascii=False)
        payload.append(
            {
                "id": call_id or f"call_{index}_{name}",
                "type": "function",
                "function": {"name": name, "arguments": args},
            }
        )
    return LLMResponse(
        content="",
        model="scripted",
        usage=usage if usage is not None else {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        finish_reason="tool_calls",
        tool_calls=payload,
    )


class ScriptedProvider(LLMProvider):
    """按预设顺序返回回复的模型提供方，并记录每次收到的消息。

    script 中的元素可以是 LLMResponse，也可以是异常实例（被调用时抛出）。
    """

    def __init__(self, script: list[Any], delay: float = 0.0):
        self.script = list(script)
        self.delay = delay
        self.calls: list[list[Message]] = []
        self.tools_seen: list[Optional[list[dict[str, Any]]]] = []
        self.configs_seen: list[LLMConfig] = []

    @property
    def call_count(self) -> int:
        return len(self.calls)

    def _next(
        self,
        messages: list[Message],
        tools: Optional[list[dict[str, Any]]],
        config: Optional[LLMConfig] = None,
    ) -> LLMResponse:
        self.calls.append(copy.deepcopy(list(messages)))
        if config is not None:
            self.configs_seen.append(copy.deepcopy(config))
        self.tools_seen.append(tools)
        if not self.script:
            raise ScriptExhausted(f"脚本已用完，这是第 {len(self.calls)} 次调用")
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return copy.deepcopy(item)

    async def complete(
        self,
        messages: list[Message],
        config: LLMConfig,
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> LLMResponse:
        if self.delay:
            await asyncio.sleep(self.delay)
        return self._next(messages, tools, config)

    async def stream(
        self,
        messages: list[Message],
        config: LLMConfig,
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> AsyncIterator[str]:
        if self.delay:
            await asyncio.sleep(self.delay)
        response = self._next(messages, tools, config)
        yield response.content


class FakeParameters(ToolParameters):
    value: str = Field(default="", description="任意字符串参数")


def make_fake_tool(
    name: str = "fake",
    *,
    output: str = "ok",
    result: Optional[ToolResult] = None,
    raises: Optional[BaseException] = None,
    duration: float = 0.0,
    timeout: Optional[float] = None,
    parameters_model: type[ToolParameters] = FakeParameters,
) -> BaseTool:
    """构造一个假工具实例。

    - output / result：返回的内容；result 优先。
    - raises：执行时抛出的异常。
    - duration：执行耗时（秒）。
    - timeout：声明的超时（秒），None 表示不声明。
    """

    attrs: dict[str, Any] = {
        "name": name,
        "description": f"Fake tool {name}",
        "parameters_model": parameters_model,
        "calls": [],
    }
    if timeout is not None:
        attrs["timeout"] = timeout

    async def execute(self, params, ctx):  # type: ignore[no-untyped-def]
        self.calls.append(params)
        if duration:
            await asyncio.sleep(duration)
        if raises is not None:
            raise raises
        if result is not None:
            return result
        return ToolResult(title=name, output=output)

    attrs["execute"] = execute
    cls = type(f"FakeTool_{name}", (BaseTool,), attrs)
    instance = cls()
    instance.calls = []
    return instance
