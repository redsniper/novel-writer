"""AgentScope runtime and a deterministic fake runtime.

A fresh Agent is constructed for every model call. Project memory lives in the
canonical files, not in a long-lived agent context, which makes resume cheap.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Protocol, TypeVar

from pydantic import BaseModel

from ..config import MODEL_CONTEXT_WINDOW, Settings, sanitize_error
from .prompts import BANNED_PHRASES  # noqa: F401  (kept near prompt policy)
from .schemas import TokenUsage

T = TypeVar("T", bound=BaseModel)
DeltaCallback = Callable[[str], Awaitable[None]]
UsageCallback = Callable[[TokenUsage], None]


class ModelUnavailable(RuntimeError):
    """The model cannot be called; the message is safe to show to the user."""


class ModelError(RuntimeError):
    """A model call failed after retries."""


class Runtime(Protocol):
    async def structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        purpose: str = "",
        temperature: float = 0.45,
        max_tokens: int = 16000,
        timeout: float = 600.0,
        thinking: bool = True,
        on_delta: DeltaCallback | None = None,
        on_usage: UsageCallback | None = None,
    ) -> T: ...

    async def chat(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.65,
        max_tokens: int = 4000,
        timeout: float = 300.0,
        on_delta: DeltaCallback | None = None,
        on_usage: UsageCallback | None = None,
    ) -> str: ...


class AgentScopeRuntime:
    """Production runtime backed by AgentScope 2.0 + DeepSeek."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _model(self, temperature: float, max_tokens: int, thinking: bool = True):
        if not self.settings.key_info.available or not self.settings.key_info.api_key:
            raise ModelUnavailable(
                "未找到 DeepSeek API Key。请设置 DEEPSEEK_API_KEY / DEEPSEEK_API_KEY_FILE，"
                "或把 key 放到 ~/.deepseek-api-key.txt 后重启应用。"
            )
        # Imports are local so health/list endpoints stay fast and testable
        # without loading the model stack.
        from agentscope.credential import DeepSeekCredential
        from agentscope.model import DeepSeekChatModel

        return DeepSeekChatModel(
            credential=DeepSeekCredential(api_key=self.settings.key_info.api_key),
            model=self.settings.model_id,
            parameters=DeepSeekChatModel.Parameters(
                max_tokens=max_tokens,
                thinking_enable=thinking,
                reasoning_effort="high" if thinking else None,
                temperature=temperature,
            ),
            stream=True,
            max_retries=3,
            retry_delay=1.5,
            context_size=MODEL_CONTEXT_WINDOW,
        )

    async def _agent(
        self,
        system_prompt: str,
        temperature: float,
        max_tokens: int,
        thinking: bool = True,
    ):
        from agentscope.agent import Agent
        from agentscope.tool import Toolkit

        return Agent(
            name="novel_director",
            system_prompt=system_prompt,
            model=self._model(temperature, max_tokens, thinking),
            toolkit=Toolkit(),
        )

    def _report_usage(self, message, on_usage: UsageCallback | None) -> None:
        """Forward the provider's token accounting for one completed call."""
        usage = getattr(message, "usage", None)
        if usage is None or on_usage is None:
            return
        input_tokens = max(0, int(getattr(usage, "input_tokens", 0) or 0))
        cache_hit_tokens = min(
            input_tokens, max(0, int(getattr(usage, "cache_input_tokens", 0) or 0))
        )
        on_usage(
            TokenUsage(
                input_tokens=input_tokens,
                output_tokens=max(0, int(getattr(usage, "output_tokens", 0) or 0)),
                cache_hit_tokens=cache_hit_tokens,
                cache_miss_tokens=input_tokens - cache_hit_tokens,
                estimated=False,
                model=self.settings.model_id,
            )
        )

    async def structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        purpose: str = "",
        temperature: float = 0.45,
        max_tokens: int = 16000,
        timeout: float = 600.0,
        thinking: bool = True,
        on_delta: DeltaCallback | None = None,
        on_usage: UsageCallback | None = None,
    ) -> T:
        from agentscope.message import UserMsg

        if on_delta:
            await on_delta(f"正在生成{purpose or '内容'}…\n")
        agent = await self._agent(system_prompt, temperature, max_tokens, thinking)
        try:
            message = await asyncio.wait_for(
                agent.reply(
                    UserMsg("user", user_prompt),
                    structured_schema=schema,
                ),
                timeout=timeout,
            )
        except TimeoutError as exc:
            raise ModelError(
                f"{purpose or '模型'}超时，请稍后重试或缩短篇幅。"
            ) from exc
        except ModelUnavailable:
            raise
        except Exception as exc:  # AgentScope/provider exceptions vary
            raise ModelError(sanitize_error(exc)) from exc
        # Record usage before validation: the provider already billed this
        # call even when the structured payload later fails to validate.
        self._report_usage(message, on_usage)
        data = message.structured_output
        if not data:
            raise ModelError(
                f"模型没有返回符合「{purpose or schema.__name__}」结构的结果。"
            )
        try:
            return schema.model_validate(data)
        except Exception as exc:
            raise ModelError(f"结构化结果校验失败：{sanitize_error(exc)}") from exc

    async def chat(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.65,
        max_tokens: int = 4000,
        timeout: float = 300.0,
        on_delta: DeltaCallback | None = None,
        on_usage: UsageCallback | None = None,
    ) -> str:
        from agentscope.event import TextBlockDeltaEvent
        from agentscope.message import UserMsg

        agent = await self._agent(system_prompt, temperature, max_tokens)
        final_text = ""
        final_message = None
        try:

            async def _run() -> None:
                nonlocal final_text, final_message
                async for event in agent.reply_stream(
                    UserMsg("user", user_prompt), yield_final_msg=True
                ):
                    if isinstance(event, TextBlockDeltaEvent):
                        if on_delta:
                            await on_delta(event.delta)
                    elif hasattr(event, "get_text_content"):
                        final_text = event.get_text_content() or final_text
                        final_message = event

            await asyncio.wait_for(_run(), timeout=timeout)
        except TimeoutError as exc:
            raise ModelError("对话超时，请重试。") from exc
        except Exception as exc:
            raise ModelError(sanitize_error(exc)) from exc
        self._report_usage(final_message, on_usage)
        return final_text.strip()


def make_runtime(settings: Settings) -> Runtime:
    if settings.fake_llm:
        from .fake_runtime import FakeRuntime

        return FakeRuntime()
    return AgentScopeRuntime(settings)
