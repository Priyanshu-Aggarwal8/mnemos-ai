"""Zero-extra-dependency multi-provider LLM adapter for Mnemos AI.

Supports:
- `google`: Gemini via `ChatGoogleGenerativeAI` (BYOK).
- `nvidia`: NVIDIA NIM OpenAI-compatible API (`https://integrate.api.nvidia.com/v1`).
- `embedroute`: Local EmbedRoute `/v1/chat/completions` (zero-CUDA GPU via wgpu).
- `ollama`: Local Ollama OpenAI-compatible endpoint (`http://127.0.0.1:11434/v1`).
- `openai_compatible`: Custom OpenAI-compatible `base_url`.
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Literal, Sequence

import httpx
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import ConfigDict, Field

from config import settings

ProviderId = Literal["google", "nvidia", "embedroute", "ollama", "openai_compatible"]

SUPPORTED_PROVIDERS: dict[str, dict[str, Any]] = {
    "google": {
        "label": "Google Gemini (BYOK)",
        "requires_api_key": True,
        "default_base_url": None,
        "suggested_models": [
            "gemini-2.5-flash",
            "gemini-2.0-flash",
            "gemini-1.5-pro",
            "gemini-1.5-flash",
        ],
    },
    "nvidia": {
        "label": "NVIDIA NIM (build.nvidia.com free dev tier)",
        "requires_api_key": True,
        "default_base_url": "https://integrate.api.nvidia.com/v1",
        "suggested_models": [
            "meta/llama-3.1-8b-instruct",
            "meta/llama-3.3-70b-instruct",
            "nvidia/nemotron-mini-4b-instruct",
            "nvidia/llama-3.1-nemotron-70b-instruct",
        ],
    },
    "embedroute": {
        "label": "EmbedRoute Local GPU (zero CUDA / wgpu)",
        "requires_api_key": False,
        "default_base_url": None,  # Derived from settings.embedroute_url
        "suggested_models": [
            "Qwen2.5-0.5B-Instruct",
        ],
    },
    "ollama": {
        "label": "Ollama Local (OpenAI-compatible)",
        "requires_api_key": False,
        "default_base_url": "http://127.0.0.1:11434/v1",
        "suggested_models": [
            "qwen2.5:1.5b",
            "llama3.2:1b",
            "llama3.2:3b",
        ],
    },
    "openai_compatible": {
        "label": "Custom OpenAI-Compatible Endpoint",
        "requires_api_key": False,
        "default_base_url": None,
        "suggested_models": [
            "default",
        ],
    },
}


def resolve_provider_base_url(provider: str, override_url: str | None = None) -> str | None:
    if override_url and override_url.strip():
        return override_url.strip().rstrip("/")
    norm = (provider or "google").lower().strip()
    if norm == "embedroute":
        if not settings.embedroute_url:
            return None
        return f"{settings.embedroute_url.strip().rstrip('/')}/v1"
    if norm == "nvidia":
        return (settings.nvidia_nim_base_url or "https://integrate.api.nvidia.com/v1").rstrip("/")
    if norm == "ollama":
        return (settings.ollama_base_url or "http://127.0.0.1:11434/v1").rstrip("/")
    return SUPPORTED_PROVIDERS.get(norm, {}).get("default_base_url")


def _messages_to_openai(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for msg in messages:
        if isinstance(msg, SystemMessage):
            converted.append({"role": "system", "content": str(msg.content)})
        elif isinstance(msg, HumanMessage):
            converted.append({"role": "user", "content": str(msg.content)})
        elif isinstance(msg, ToolMessage):
            converted.append(
                {
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id,
                    "content": str(msg.content),
                }
            )
        elif isinstance(msg, AIMessage):
            entry: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
            if msg.tool_calls:
                entry["tool_calls"] = [
                    {
                        "id": tc.get("id") or f"call_{uuid.uuid4().hex[:8]}",
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": json.dumps(tc.get("args", {})),
                        },
                    }
                    for tc in msg.tool_calls
                ]
            converted.append(entry)
        else:
            converted.append({"role": "user", "content": str(msg.content)})
    return converted


def _parse_tool_calls(raw_calls: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not raw_calls:
        return []
    parsed: list[dict[str, Any]] = []
    for call in raw_calls:
        fn = call.get("function") or {}
        name = str(fn.get("name", "")).strip()
        if not name:
            continue
        raw_args = fn.get("arguments", "{}")
        if isinstance(raw_args, dict):
            args = raw_args
        else:
            try:
                args = json.loads(raw_args or "{}")
                if not isinstance(args, dict):
                    args = {"input": args}
            except (json.JSONDecodeError, TypeError):
                args = {"input": str(raw_args)}
        parsed.append(
            {
                "id": str(call.get("id") or f"call_{uuid.uuid4().hex[:8]}"),
                "name": name,
                "args": args,
                "type": "tool_call",
            }
        )
    return parsed


class OpenAICompatibleChatModel(BaseChatModel):
    """Minimal LangChain BaseChatModel backed by any `/v1/chat/completions` API."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    model_name: str = Field(...)
    base_url: str = Field(...)
    api_key: str | None = Field(default=None)
    temperature: float = Field(default=0.0)
    timeout_seconds: float = Field(default=60.0)
    bound_tools: list[dict[str, Any]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "openai-compatible-http"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Any | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable:
        formatted = [convert_to_openai_tool(t) for t in tools]
        cloned = self.model_copy(update={"bound_tools": formatted})
        if tool_choice:
            return cloned.bind(tool_choice=tool_choice, **kwargs)
        return cloned

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": _messages_to_openai(messages),
            "temperature": self.temperature,
        }
        if stop:
            payload["stop"] = stop
        if self.bound_tools:
            payload["tools"] = self.bound_tools
            if kwargs.get("tool_choice"):
                payload["tool_choice"] = kwargs["tool_choice"]

        url = f"{self.base_url.rstrip('/')}/chat/completions"
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        choices = data.get("choices") or []
        if not choices:
            raise ValueError(f"Empty choices returned by {url}")
        msg_obj = choices[0].get("message") or {}
        content = msg_obj.get("content") or ""
        tool_calls = _parse_tool_calls(msg_obj.get("tool_calls"))
        ai_message = AIMessage(content=content, tool_calls=tool_calls)
        return ChatResult(generations=[ChatGeneration(message=ai_message)])


def build_chat_model(
    *,
    provider: str,
    model_name: str,
    api_key: str | None = None,
    base_url: str | None = None,
    temperature: float = 0.0,
) -> BaseChatModel:
    norm = (provider or "google").lower().strip()
    if norm == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI
        if not api_key:
            raise ValueError("No Google API key configured for this organization.")
        return ChatGoogleGenerativeAI(
            model=model_name,
            temperature=temperature,
            api_key=api_key,
        )

    resolved_url = resolve_provider_base_url(norm, base_url)
    if not resolved_url:
        raise ValueError(
            f"Provider '{norm}' requires a configured base URL "
            "(for example EMBEDROUTE_URL for embedroute)."
        )

    meta = SUPPORTED_PROVIDERS.get(norm)
    if meta and meta["requires_api_key"] and not api_key:
        raise ValueError(
            f"No API key configured for provider '{norm}'. Add one in Settings."
        )

    return OpenAICompatibleChatModel(
        model_name=model_name,
        base_url=resolved_url,
        api_key=api_key or "not-required",
        temperature=temperature,
        timeout_seconds=settings.llm_timeout_seconds,
    )
