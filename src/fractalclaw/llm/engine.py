"""LLM Engine for Agent communication with language models."""

from __future__ import annotations

import asyncio
import contextvars
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, AsyncIterator, Callable, Optional

from fractalclaw.common.run_context import RunContext

logger = logging.getLogger(__name__)

# 流式调用结束时由提供方写入用量。ContextVar 按 asyncio 任务隔离，并行的节点互不干扰。
_STREAM_USAGE: contextvars.ContextVar[Optional[dict[str, int]]] = contextvars.ContextVar(
    "fractalclaw_stream_usage", default=None
)


class LLMErrorType(Enum):
    """LLM 错误类型枚举"""
    NETWORK_ERROR = "network_error"
    TIMEOUT = "timeout"
    RATE_LIMIT = "rate_limit"
    AUTH_ERROR = "auth_error"
    MODEL_ERROR = "model_error"
    STREAM_ERROR = "stream_error"
    UNKNOWN = "unknown"


class LLMException(Exception):
    """LLM 异常基类"""
    def __init__(self, message: str, error_type: LLMErrorType = LLMErrorType.UNKNOWN, retryable: bool = False):
        super().__init__(message)
        self.error_type = error_type
        self.retryable = retryable


class CircuitBreaker:
    """熔断器实现"""
    
    STATE_CLOSED = "closed"
    STATE_OPEN = "open"
    STATE_HALF_OPEN = "half_open"
    
    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: float = 60.0,
        half_open_max_calls: int = 3,
    ):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.half_open_max_calls = half_open_max_calls
        self._state = self.STATE_CLOSED
        self._failure_count = 0
        self._last_failure_time: Optional[float] = None
        self._half_open_calls = 0
    
    @property
    def state(self) -> str:
        if self._state == self.STATE_OPEN:
            if self._last_failure_time and (time.time() - self._last_failure_time) >= self.recovery_timeout:
                self._state = self.STATE_HALF_OPEN
                self._half_open_calls = 0
        return self._state
    
    def can_execute(self) -> bool:
        state = self.state
        if state == self.STATE_CLOSED:
            return True
        if state == self.STATE_HALF_OPEN:
            return self._half_open_calls < self.half_open_max_calls
        return False
    
    def record_success(self) -> None:
        if self._state == self.STATE_HALF_OPEN:
            self._state = self.STATE_CLOSED
            self._failure_count = 0
            logger.info("Circuit breaker recovered, state changed to CLOSED")
    
    def record_failure(self) -> None:
        self._failure_count += 1
        self._last_failure_time = time.time()
        
        if self._state == self.STATE_HALF_OPEN:
            self._state = self.STATE_OPEN
            logger.warning("Circuit breaker opened from HALF_OPEN state")
        elif self._failure_count >= self.failure_threshold:
            self._state = self.STATE_OPEN
            logger.warning(f"Circuit breaker opened after {self._failure_count} failures")


class MessageRole(Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass
class Message:
    role: MessageRole
    content: str
    name: Optional[str] = None
    tool_call_id: Optional[str] = None
    tool_calls: Optional[list[dict[str, Any]]] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMConfig:
    model: str = ""
    temperature: float = 0.7
    max_tokens: int = 4096
    top_p: float = 1.0
    stream: bool = True
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    timeout: float = 60.0
    max_retries: int = 3
    retry_delay: float = 1.0
    response_format: Optional[dict[str, Any]] = None


@dataclass
class LLMResponse:
    content: str
    model: str
    usage: dict[str, int]
    finish_reason: str
    tool_calls: Optional[list[dict[str, Any]]] = None
    raw_response: Optional[dict[str, Any]] = None


class LLMProvider(ABC):
    @abstractmethod
    async def complete(
        self,
        messages: list[Message],
        config: LLMConfig,
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> LLMResponse:
        pass

    @abstractmethod
    async def stream(
        self,
        messages: list[Message],
        config: LLMConfig,
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> AsyncIterator[str]:
        pass


class LLMEngine:
    def __init__(
        self,
        config: LLMConfig,
        provider: Optional[LLMProvider] = None,
        circuit_breaker: Optional[CircuitBreaker] = None,
    ):
        self.config = config
        self._provider = provider
        self._provider_pool: Optional[Any] = None
        self._context: list[Message] = []
        self._system_prompt: Optional[str] = None
        self._on_token: Optional[Callable[[str], None]] = None
        self._on_tool_call: Optional[Callable[[dict[str, Any]], None]] = None
        self._circuit_breaker = circuit_breaker or CircuitBreaker()
        self._on_error: Optional[Callable[[LLMException], None]] = None
        self._on_call: Optional[Callable[[dict[str, Any]], None]] = None
        self._run_context: Optional[RunContext] = None
        self._node_id: str = ""
        # v2 路径的调用标签（角色、档位），随 on_call 上报；未设置时不上报
        self._harness_labels: dict[str, str] = {}

    def set_harness_labels(self, role: Optional[str] = None, tier: Optional[str] = None) -> None:
        """设置 v2 路径中本引擎的角色（planner、executor）和模型档位（strong、small）。"""
        labels = {"harness_role": role, "harness_tier": tier}
        self._harness_labels = {k: v for k, v in labels.items() if v}

    def set_run_context(self, run_context: Optional[RunContext], node_id: str) -> None:
        """设置运行上下文：每次调用前检查取消和预算，调用后把用量记入账本。"""
        self._run_context = run_context
        self._node_id = node_id

    def set_provider(self, provider: LLMProvider) -> None:
        self._provider = provider

    def set_provider_pool(self, pool: Any) -> None:
        """设置 Provider 池，支持多 Provider 路由。"""
        self._provider_pool = pool

    def _resolve_provider(self, provider_name: Optional[str] = None) -> LLMProvider:
        """解析当前配置对应的 provider。

        如果指定了 provider_name 且有 provider_pool，则从池中获取对应 provider。
        否则使用默认 provider。
        """
        if provider_name and self._provider_pool:
            provider = self._provider_pool.get_provider(provider_name)
            if provider:
                return provider
            logger.warning("Provider %s 不可用，使用默认 provider", provider_name)
        if self._provider:
            return self._provider
        raise RuntimeError("LLM provider not set")

    def set_system_prompt(self, prompt: str) -> None:
        self._system_prompt = prompt

    def set_callbacks(
        self,
        on_token: Optional[Callable[[str], None]] = None,
        on_tool_call: Optional[Callable[[dict[str, Any]], None]] = None,
        on_error: Optional[Callable[[LLMException], None]] = None,
        on_call: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> None:
        if on_token is not None:
            self._on_token = on_token
        if on_tool_call is not None:
            self._on_tool_call = on_tool_call
        if on_error is not None:
            self._on_error = on_error
        if on_call is not None:
            self._on_call = on_call

    def _classify_error(self, error: Exception) -> LLMException:
        """根据异常特征分类错误类型"""
        error_str = str(error).lower()
        
        if "timeout" in error_str or "timed out" in error_str:
            return LLMException(str(error), LLMErrorType.TIMEOUT, retryable=True)
        if "429" in error_str or "rate" in error_str or "overload" in error_str:
            return LLMException(str(error), LLMErrorType.RATE_LIMIT, retryable=True)
        if "401" in error_str or "403" in error_str or "auth" in error_str or "unauthorized" in error_str:
            return LLMException(str(error), LLMErrorType.AUTH_ERROR, retryable=False)
        if "connection" in error_str or "network" in error_str or "dns" in error_str:
            return LLMException(str(error), LLMErrorType.NETWORK_ERROR, retryable=True)
        if "model" in error_str or "not found" in error_str:
            return LLMException(str(error), LLMErrorType.MODEL_ERROR, retryable=False)
        
        return LLMException(str(error), LLMErrorType.UNKNOWN, retryable=True)

    def add_message(self, message: Message) -> None:
        self._context.append(message)

    def add_user_message(self, content: str) -> None:
        self.add_message(Message(role=MessageRole.USER, content=content))

    def add_assistant_message(
        self,
        content: str,
        tool_calls: Optional[list[dict[str, Any]]] = None,
    ) -> None:
        if not content and not tool_calls:
            return
        
        if not content and tool_calls:
            content = ""
        self.add_message(
            Message(role=MessageRole.ASSISTANT, content=content, tool_calls=tool_calls)
        )

    def add_tool_result(
        self,
        tool_call_id: str,
        name: str,
        content: str,
    ) -> None:
        self.add_message(
            Message(
                role=MessageRole.TOOL,
                content=content,
                name=name,
                tool_call_id=tool_call_id,
            )
        )

    def get_context(self) -> list[Message]:
        messages = []
        if self._system_prompt:
            messages.append(Message(role=MessageRole.SYSTEM, content=self._system_prompt))
        messages.extend(self._context)
        return messages

    def clear_context(self) -> None:
        self._context.clear()

    def _checkpoint(self) -> None:
        if self._run_context is not None:
            self._run_context.check()

    def _estimate_tokens(self, messages: list[Message], content: str) -> tuple[int, int]:
        input_tokens = sum(self.get_token_count(m.content or "") for m in messages)
        return max(input_tokens, 1), max(self.get_token_count(content), 1)

    def _report_call(
        self,
        messages: list[Message],
        started: float,
        streamed: bool,
        response: Optional[LLMResponse] = None,
        error: Optional[LLMException] = None,
    ) -> None:
        """把一次模型调用记入账本并通知 on_call。没有运行上下文和回调时什么也不做。"""
        if self._run_context is None and self._on_call is None:
            return
        duration = time.monotonic() - started
        model = self.config.model or (response.model if response else "")
        input_tokens = output_tokens = 0
        estimated = False
        cost: Optional[float] = None
        if response is not None:
            usage = response.usage or {}
            input_tokens = int(usage.get("prompt_tokens") or 0)
            output_tokens = int(usage.get("completion_tokens") or 0)
            # 没有用量，或用量字段齐全但全为 0（部分兼容接口如此）：按文本估算，不记 0
            if not (input_tokens or output_tokens):
                input_tokens, output_tokens = self._estimate_tokens(messages, response.content)
                estimated = True
            if self._run_context is not None:
                cost = self._run_context.cost_for(model, input_tokens, output_tokens)
                self._run_context.ledger.record(
                    self._node_id, input_tokens, output_tokens, cost, duration
                )
        if self._on_call is None:
            return
        self._on_call(
            {
                **({"harness_labels": dict(self._harness_labels)} if self._harness_labels else {}),
                "node_id": self._node_id,
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost": cost,
                "duration": duration,
                "success": response is not None,
                "error_type": error.error_type.value if error else None,
                "error": str(error) if error else None,
                "streamed": streamed,
                "usage_estimated": estimated,
                "messages": [
                    {
                        "role": m.role.value,
                        "content": m.content,
                        "name": m.name,
                        "tool_call_id": m.tool_call_id,
                        "tool_calls": m.tool_calls,
                    }
                    for m in messages
                ],
                "response": {
                    "content": response.content if response else None,
                    "tool_calls": response.tool_calls if response else None,
                    "finish_reason": response.finish_reason if response else None,
                },
            }
        )

    async def chat(
        self,
        user_input: str,
        tools: Optional[list[dict[str, Any]]] = None,
        provider_name: Optional[str] = None,
    ) -> LLMResponse:
        self._resolve_provider(provider_name)
        self.add_user_message(user_input)
        return await self.continue_chat(tools=tools, provider_name=provider_name)

    async def continue_chat(
        self,
        tools: Optional[list[dict[str, Any]]] = None,
        provider_name: Optional[str] = None,
    ) -> LLMResponse:
        """把现有对话原样发给模型，不追加用户消息。用于工具调用之后的续接轮次。"""
        provider = self._resolve_provider(provider_name)
        messages = self.get_context()

        if tools:
            return await self._complete(messages, tools, provider)
        elif self.config.stream:
            return await self._stream_and_collect(messages, tools, provider)
        else:
            return await self._complete(messages, tools, provider)

    async def _complete(
        self,
        messages: list[Message],
        tools: Optional[list[dict[str, Any]]] = None,
        provider: Optional[LLMProvider] = None,
    ) -> LLMResponse:
        provider = provider or self._provider
        if not provider:
            raise RuntimeError("LLM provider not set")

        self._checkpoint()

        if not self._circuit_breaker.can_execute():
            raise LLMException(
                "Circuit breaker is open, requests are blocked",
                LLMErrorType.RATE_LIMIT,
                retryable=False
            )

        started = time.monotonic()
        last_exception: Optional[Exception] = None
        for attempt in range(self.config.max_retries + 1):
            try:
                response = await provider.complete(messages, self.config, tools)
                self._circuit_breaker.record_success()

                self.add_assistant_message(response.content, response.tool_calls)
                self._report_call(messages, started, streamed=False, response=response)

                if response.tool_calls and self._on_tool_call:
                    for tool_call in response.tool_calls:
                        self._on_tool_call(tool_call)

                return response
            except Exception as e:
                last_exception = e
                llm_error = self._classify_error(e)

                if self._on_error:
                    self._on_error(llm_error)

                if not llm_error.retryable or attempt >= self.config.max_retries:
                    self._circuit_breaker.record_failure()
                    self._report_call(messages, started, streamed=False, error=llm_error)
                    raise llm_error from e

                wait_time = self.config.retry_delay * (2 ** attempt)
                logger.warning(
                    f"Complete error ({llm_error.error_type.value}), "
                    f"retrying in {wait_time}s (attempt {attempt + 1}/{self.config.max_retries})"
                )
                await asyncio.sleep(wait_time)
                # 等待期间运行可能已被取消或超出预算：重试前再检查一次，不再发起新的调用
                self._checkpoint()

        self._circuit_breaker.record_failure()
        raise self._classify_error(last_exception) if last_exception else LLMException("Unknown error")

    async def _stream_and_collect(
        self,
        messages: list[Message],
        tools: Optional[list[dict[str, Any]]] = None,
        provider: Optional[LLMProvider] = None,
    ) -> LLMResponse:
        provider = provider or self._provider
        if not provider:
            raise RuntimeError("LLM provider not set")

        self._checkpoint()

        if not self._circuit_breaker.can_execute():
            raise LLMException(
                "Circuit breaker is open, requests are blocked",
                LLMErrorType.RATE_LIMIT,
                retryable=False
            )

        started = time.monotonic()
        last_exception: Optional[Exception] = None

        for attempt in range(self.config.max_retries + 1):
            # 每次尝试从空开始：失败的尝试已收到的分块不能拼进重试的结果
            content_chunks: list[str] = []
            try:
                _STREAM_USAGE.set(None)
                async for chunk in provider.stream(messages, self.config, tools):
                    content_chunks.append(chunk)
                    if self._on_token:
                        self._on_token(chunk)

                self._circuit_breaker.record_success()
                full_content = "".join(content_chunks)
                self.add_assistant_message(full_content)

                response = LLMResponse(
                    content=full_content,
                    model=self.config.model,
                    usage=_STREAM_USAGE.get() or {},
                    finish_reason="stop",
                )
                self._report_call(messages, started, streamed=True, response=response)
                return response
            except Exception as e:
                last_exception = e
                llm_error = self._classify_error(e)
                
                if self._on_error:
                    self._on_error(llm_error)
                
                if not llm_error.retryable or attempt >= self.config.max_retries:
                    self._circuit_breaker.record_failure()
                    self._report_call(messages, started, streamed=True, error=llm_error)
                    raise llm_error from e

                wait_time = self.config.retry_delay * (2 ** attempt)
                logger.warning(
                    f"Stream error ({llm_error.error_type.value}), "
                    f"retrying in {wait_time}s (attempt {attempt + 1}/{self.config.max_retries})"
                )
                await asyncio.sleep(wait_time)
                # 等待期间运行可能已被取消或超出预算：重试前再检查一次，不再发起新的调用
                self._checkpoint()
        
        self._circuit_breaker.record_failure()
        raise self._classify_error(last_exception) if last_exception else LLMException("Unknown error")

    async def stream(
        self,
        user_input: str,
        tools: Optional[list[dict[str, Any]]] = None,
        provider_name: Optional[str] = None,
    ) -> AsyncIterator[str]:
        provider = self._resolve_provider(provider_name)

        self.add_user_message(user_input)
        messages = self.get_context()

        content_chunks: list[str] = []

        async for chunk in provider.stream(messages, self.config, tools):
            content_chunks.append(chunk)
            if self._on_token:
                self._on_token(chunk)
            yield chunk

        full_content = "".join(content_chunks)
        self.add_assistant_message(full_content)

    def get_token_count(self, text: str) -> int:
        return len(text) // 4

    def should_compress_context(self, max_tokens: int = 8000) -> bool:
        total_tokens = sum(
            self.get_token_count(msg.content) for msg in self._context
        )
        return total_tokens > max_tokens


class OpenAICompatibleProvider(LLMProvider):
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: Optional[str] = None,
    ):
        try:
            # 超时对象取自 openai 包本身：openai 1.x 中它就是 httpx.Timeout，3.x 改用 httpx2，
            # 直接传 httpx.Timeout 在 3.x 下会在构造时抛出 TypeError
            from openai import AsyncOpenAI, Timeout
        except ImportError:
            raise ImportError(
                "openai package is required. Install it with: pip install openai"
            )
        
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=Timeout(connect=30.0, read=600.0, write=600.0, pool=600.0),
        )
        self._default_model = model

    def _messages_to_openai_format(
        self,
        messages: list[Message],
    ) -> list[dict[str, Any]]:
        openai_messages: list[dict[str, Any]] = []

        for msg in messages:
            openai_msg: dict[str, Any] = {"role": msg.role.value}

            if msg.content is not None:
                openai_msg["content"] = msg.content
            elif msg.role == MessageRole.ASSISTANT and msg.tool_calls:
                openai_msg["content"] = ""

            if msg.name:
                openai_msg["name"] = msg.name

            if msg.tool_call_id:
                openai_msg["tool_call_id"] = msg.tool_call_id

            if msg.tool_calls:
                openai_msg["tool_calls"] = msg.tool_calls

            openai_messages.append(openai_msg)

        return openai_messages

    def _parse_tool_calls(
        self,
        response_tool_calls: Optional[list[Any]],
    ) -> Optional[list[dict[str, Any]]]:
        if not response_tool_calls:
            return None

        tool_calls = []
        for tc in response_tool_calls:
            tool_calls.append({
                "id": tc.id,
                "type": tc.type,
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                },
            })
        return tool_calls

    async def complete(
        self,
        messages: list[Message],
        config: LLMConfig,
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> LLMResponse:
        model = config.model or self._default_model
        if not model:
            raise ValueError("Model must be specified in config or provider")

        openai_messages = self._messages_to_openai_format(messages)

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": openai_messages,
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
            "top_p": config.top_p,
        }

        if tools:
            kwargs["tools"] = tools

        if config.response_format:
            kwargs["response_format"] = config.response_format

        last_exception = None
        for attempt in range(config.max_retries + 1):
            try:
                response = await self._client.chat.completions.create(**kwargs)

                choice = response.choices[0]

                tool_calls = self._parse_tool_calls(choice.message.tool_calls)

                usage = {}
                if response.usage:
                    usage = {
                        "prompt_tokens": response.usage.prompt_tokens,
                        "completion_tokens": response.usage.completion_tokens,
                        "total_tokens": response.usage.total_tokens,
                    }

                return LLMResponse(
                    content=choice.message.content or "",
                    model=response.model,
                    usage=usage,
                    finish_reason=choice.finish_reason or "stop",
                    tool_calls=tool_calls,
                    raw_response=response.model_dump() if hasattr(response, "model_dump") else None,
                )
            except Exception as e:
                last_exception = e
                error_str = str(e)
                is_rate_limit = "429" in error_str or "rate" in error_str.lower() or "overload" in error_str.lower()
                
                if is_rate_limit and attempt < config.max_retries:
                    wait_time = config.retry_delay * (2 ** attempt)
                    logger.warning(f"Rate limit hit (429), retrying in {wait_time}s (attempt {attempt + 1}/{config.max_retries})")
                    await asyncio.sleep(wait_time)
                else:
                    raise
        
        raise last_exception

    async def stream(
        self,
        messages: list[Message],
        config: LLMConfig,
        tools: Optional[list[dict[str, Any]]] = None,
    ) -> AsyncIterator[str]:
        model = config.model or self._default_model
        if not model:
            raise ValueError("Model must be specified in config or provider")

        openai_messages = self._messages_to_openai_format(messages)

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": openai_messages,
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
            "top_p": config.top_p,
            "stream": True,
            "stream_options": {"include_usage": True},
        }

        if tools:
            kwargs["tools"] = tools

        last_exception = None
        for attempt in range(config.max_retries + 1):
            yielded = False
            try:
                try:
                    stream = await self._client.chat.completions.create(**kwargs)
                except Exception as e:
                    # 部分兼容接口不认 stream_options：去掉后重试一次，用量改由引擎估算
                    if "stream_options" in kwargs and "stream_options" in str(e):
                        kwargs.pop("stream_options")
                        stream = await self._client.chat.completions.create(**kwargs)
                    else:
                        raise

                async for chunk in stream:
                    usage = getattr(chunk, "usage", None)
                    if usage:
                        _STREAM_USAGE.set(
                            {
                                "prompt_tokens": usage.prompt_tokens,
                                "completion_tokens": usage.completion_tokens,
                                "total_tokens": usage.total_tokens,
                            }
                        )
                    if chunk.choices and len(chunk.choices) > 0:
                        delta = chunk.choices[0].delta
                        if delta.content:
                            yielded = True
                            yield delta.content
                return
            except Exception as e:
                last_exception = e
                error_str = str(e)
                is_rate_limit = "429" in error_str or "rate" in error_str.lower() or "overload" in error_str.lower()
                
                # 已交出的内容收不回：此时重试会把整段回复再吐一次。交给调用方整体重试
                if is_rate_limit and not yielded and attempt < config.max_retries:
                    wait_time = config.retry_delay * (2 ** attempt)
                    logger.warning(f"Rate limit hit (429) in stream, retrying in {wait_time}s (attempt {attempt + 1}/{config.max_retries})")
                    await asyncio.sleep(wait_time)
                else:
                    raise
        
        raise last_exception
