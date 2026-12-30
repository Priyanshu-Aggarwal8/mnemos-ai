"""Local-first, zero-BYOK multi-provider LLM adapter for Mnemos AI.

Supports open-source OpenAI-compatible inference servers only:
- `embedroute`: Local EmbedRoute `/v1/chat/completions` (zero-CUDA GPU via wgpu).
- `ollama`: Local Ollama endpoint (`http://127.0.0.1:11434/v1`).
- `openai_compatible`: Custom open-source endpoint (vLLM, llama.cpp, LM Studio, TGI).
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any, Callable, Literal, Sequence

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

ProviderId = Literal["embedroute", "ollama", "openai_compatible"]
DEFAULT_PROVIDER = "embedroute"
DEFAULT_MODEL = "Qwen2.5-0.5B-Instruct"

SUPPORTED_PROVIDERS: dict[str, dict[str, Any]] = {
    "embedroute": {
        "label": "EmbedRoute Local GPU (Zero-CUDA / wgpu)",
        "requires_api_key": False,
        "default_base_url": None,  # Derived from settings.embedroute_url
        "suggested_models": [
            "Qwen2.5-0.5B-Instruct",
        ],
    },
    "ollama": {
        "label": "Ollama Local (Open Source)",
        "requires_api_key": False,
        "default_base_url": "http://127.0.0.1:11434/v1",
        "suggested_models": [
            "qwen2.5:1.5b",
            "llama3.2:1b",
            "llama3.2:3b",
            "mistral:7b",
        ],
    },
    "openai_compatible": {
        "label": "Open-Source Endpoint (vLLM / llama.cpp / LM Studio)",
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
    norm = (provider or DEFAULT_PROVIDER).lower().strip()
    if norm == "embedroute":
        if not settings.embedroute_url:
            return None
        return f"{settings.embedroute_url.strip().rstrip('/')}/v1"
    if norm == "ollama":
        return (settings.ollama_base_url or "http://127.0.0.1:11434/v1").rstrip("/")
    return SUPPORTED_PROVIDERS.get(norm, {}).get("default_base_url")


def _flatten_content(content: Any) -> str:
    """Flatten LangChain string / multimodal list content blocks into plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text") or item.get("content")
                if text is not None:
                    parts.append(str(text))
            else:
                parts.append(str(item))
        return "\n".join(p for p in parts if p)
    return str(content)


def _messages_to_openai(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for msg in messages:
        if isinstance(msg, SystemMessage):
            converted.append({"role": "system", "content": _flatten_content(msg.content)})
        elif isinstance(msg, HumanMessage):
            converted.append({"role": "user", "content": _flatten_content(msg.content)})
        elif isinstance(msg, ToolMessage):
            converted.append(
                {
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id,
                    "content": _flatten_content(msg.content),
                }
            )
        elif isinstance(msg, AIMessage):
            flat = _flatten_content(msg.content)
            if not flat.strip() and not msg.tool_calls:
                continue
            entry: dict[str, Any] = {"role": "assistant", "content": flat}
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
            converted.append({"role": "user", "content": _flatten_content(msg.content)})
    return converted


def _normalize_stop_reason(finish_reason: str | None, has_tool_calls: bool) -> str:
    """Map OpenAI/vLLM finish_reason values onto Anthropic-style stop_reason tokens."""
    if has_tool_calls or finish_reason == "tool_calls":
        return "tool_use"
    if finish_reason == "length":
        return "max_tokens"
    if finish_reason in ("stop", None, ""):
        return "end_turn"
    return str(finish_reason)


def _pack_messages_to_budget(
    messages: list[dict[str, Any]],
    *,
    max_chars: int = 2400,
    keep_system: bool = True,
) -> list[dict[str, Any]]:
    """Pack multi-turn history within a character budget (preserving system + most recent turns).

    Follows OpenAI/Anthropic best practice: never drop the system instruction or orphan a
    tool response from its preceding assistant tool_calls block.
    """
    if not messages:
        return []

    sys_msgs = [m for m in messages if m.get("role") == "system"] if keep_system else []
    conv_msgs = [m for m in messages if m.get("role") != "system"]
    if not conv_msgs:
        return sys_msgs[:1]

    used = sum(len(str(m.get("content") or "")) for m in sys_msgs)
    kept_rev: list[dict[str, Any]] = []
    for msg in reversed(conv_msgs):
        cost = len(str(msg.get("content") or "")) + len(json.dumps(msg.get("tool_calls") or []))
        if kept_rev and used + cost > max_chars:
            # Never leave an orphaned tool message at the front of the window
            if msg.get("role") == "tool":
                kept_rev.append(msg)
                used += cost
            break
        kept_rev.append(msg)
        used += cost

    kept = list(reversed(kept_rev))
    # Drop any leading orphan tool message whose assistant tool_calls fell outside budget
    while kept and kept[0].get("role") == "tool":
        kept.pop(0)
    return (sys_msgs + kept) if kept else (sys_msgs + [conv_msgs[-1]])


def _strip_echo_prefix(content: str, last_user: str | None) -> str:
    """Clean stray role prefixes and exact prompt echoes produced by flat-template backends."""
    cleaned = re.sub(r"^[\ufe0f\s]*(?:user|assistant)\s*:\s*", "", content or "", flags=re.IGNORECASE).strip()
    if last_user:
        lu = last_user.strip()
        if lu and cleaned.lower().startswith(lu.lower()) and len(cleaned) > len(lu) + 4:
            cleaned = cleaned[len(lu):].lstrip(" :\n\r-")
        elif len(lu) > 20:
            # Check if model echoed tail half of prompt (e.g. "10000 at 10 percent...")
            tail = lu[min(12, len(lu) // 3):].strip()
            if tail and cleaned.lower().startswith(tail.lower()) and len(cleaned) > len(tail) + 4:
                cleaned = cleaned[len(tail):].lstrip(" :\n\r-")
    return cleaned.strip()


def _trim_incomplete_tail(text: str) -> str:
    """When hitting max_tokens mid-sentence, trim back to the last clean sentence boundary if reasonable."""
    t = (text or "").rstrip()
    if not t:
        return t
    if t[-1] in ".!?\"'`":
        return t
    # Only trim if there is a clean boundary in the latter 65% of the reply
    best = max(t.rfind(". "), t.rfind(".\n"), t.rfind("! "), t.rfind("? "))
    if best >= int(len(t) * 0.35):
        return t[: best + 1].rstrip()
    return t + " …"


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
    """Minimal LangChain BaseChatModel backed by any local/open-source `/v1/chat/completions` API."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    model_name: str = Field(...)
    base_url: str = Field(...)
    api_key: str | None = Field(default=None)
    temperature: float = Field(default=0.0)
    timeout_seconds: float = Field(default=60.0)
    bound_tools: list[dict[str, Any]] = Field(default_factory=list)
    token_callback: Callable[[str], None] | None = Field(default=None, exclude=True)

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

    def _raise_for_backend_error(self, status_code: int, raw_text: str, url: str) -> None:
        detail = ""
        try:
            body = json.loads(raw_text)
            detail = str(body.get("error") or body.get("detail") or body)
        except Exception:
            detail = raw_text.strip()[:400]
        raise RuntimeError(
            f"LLM backend {self.model_name} ({url}) returned HTTP {status_code}: {detail}"
        )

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
            "max_tokens": settings.llm_max_tokens,
        }
        if stop:
            payload["stop"] = stop
        else:
            payload["stop"] = ["<|endoftext|>", "<|im_end|>"]
        if self.bound_tools:
            payload["tools"] = self.bound_tools
            if kwargs.get("tool_choice"):
                payload["tool_choice"] = kwargs["tool_choice"]

        url = f"{self.base_url.rstrip('/')}/chat/completions"

        # Pack conversation history cleanly within context budget instead of discarding prior turns
        is_embedroute_local = "127.0.0.1:8080" in self.base_url or "localhost:8080" in self.base_url
        last_user = next(
            (m["content"] for m in reversed(payload["messages"]) if m.get("role") == "user" and m.get("content", "").strip()),
            None,
        )
        if is_embedroute_local:
            payload["max_tokens"] = min(int(settings.llm_max_tokens or 192), 192)
            payload["temperature"] = 0.0
            # Preserve recent multi-turn context (up to ~1400 chars) without overwhelming 0.5B flat template
            payload["messages"] = _pack_messages_to_budget(
                payload["messages"],
                max_chars=1400,
                keep_system=False,
            )
            # If packed history still exceeds 2 turns and is purely greeting/short, keep last 4 messages
            if len(payload["messages"]) > 4:
                payload["messages"] = payload["messages"][-4:]
        else:
            payload["messages"] = _pack_messages_to_budget(
                payload["messages"],
                max_chars=12000,
                keep_system=True,
            )

        def _invoke_once(req_payload: dict[str, Any]) -> tuple[str, list[dict[str, Any]], str | None]:
            if self.token_callback and not self.bound_tools:
                stream_payload = dict(req_payload, stream=True)
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    with client.stream("POST", url, json=stream_payload, headers=headers) as resp:
                        if resp.status_code >= 400:
                            raw = resp.read().decode("utf-8", errors="replace")
                            self._raise_for_backend_error(resp.status_code, raw, url)
                        ctype = (resp.headers.get("content-type") or "").lower()
                        if "text/event-stream" in ctype:
                            chunks: list[str] = []
                            tool_delta_map: dict[int, dict[str, Any]] = {}
                            finish_reason: str | None = None
                            for line in resp.iter_lines():
                                if not line or not line.startswith("data:"):
                                    continue
                                raw_data = line[5:].strip()
                                if raw_data == "[DONE]":
                                    break
                                try:
                                    evt = json.loads(raw_data)
                                except json.JSONDecodeError:
                                    continue
                                choices = evt.get("choices") or []
                                if not choices:
                                    continue
                                if choices[0].get("finish_reason"):
                                    finish_reason = str(choices[0]["finish_reason"])
                                delta = choices[0].get("delta") or {}
                                text = delta.get("content") or ""
                                if text:
                                    chunks.append(text)
                                    try:
                                        self.token_callback(text)
                                    except Exception:
                                        pass
                                for tc in delta.get("tool_calls") or []:
                                    idx = int(tc.get("index", 0))
                                    slot = tool_delta_map.setdefault(
                                        idx,
                                        {"id": tc.get("id") or f"call_{uuid.uuid4().hex[:8]}", "function": {"name": "", "arguments": ""}},
                                    )
                                    fn = tc.get("function") or {}
                                    if fn.get("name"):
                                        slot["function"]["name"] += str(fn["name"])
                                    if fn.get("arguments"):
                                        slot["function"]["arguments"] += str(fn["arguments"])
                            return (
                                "".join(chunks),
                                _parse_tool_calls(list(tool_delta_map.values())) if tool_delta_map else [],
                                finish_reason,
                            )
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
            else:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.post(url, json=req_payload, headers=headers)
                    if resp.status_code >= 400:
                        self._raise_for_backend_error(resp.status_code, resp.text, url)
                    data = resp.json()

            choices = data.get("choices") or []
            if not choices:
                raise ValueError(f"Empty choices returned by {url}")
            finish_reason = choices[0].get("finish_reason")
            msg_obj = choices[0].get("message") or {}
            content_str = (msg_obj.get("content") or "").strip()
            if content_str and self.token_callback:
                try:
                    self.token_callback(content_str)
                except Exception:
                    pass
            return content_str, _parse_tool_calls(msg_obj.get("tool_calls")), finish_reason

        content, tool_calls, finish_reason = _invoke_once(payload)
        if not content.strip() and not tool_calls:
            # Retry once with concise single-turn prompt if multi-turn flat template stopped empty
            retry_payload = dict(payload)
            retry_payload.pop("stop", None)
            if is_embedroute_local and last_user:
                retry_payload["messages"] = [{"role": "user", "content": last_user}]
            content, tool_calls, finish_reason = _invoke_once(retry_payload)
            content = content.replace("<|endoftext|>", "").replace("<|im_end|>", "").strip()

        if is_embedroute_local and content:
            content = _strip_echo_prefix(content, last_user)

        stop_reason = _normalize_stop_reason(finish_reason, bool(tool_calls))
        if stop_reason == "max_tokens" and content:
            content = _trim_incomplete_tail(content)

        ai_message = AIMessage(
            content=content,
            tool_calls=tool_calls,
            response_metadata={
                "stop_reason": stop_reason,
                "finish_reason": finish_reason or ("stop" if not tool_calls else "tool_calls"),
                "packed_messages": len(payload["messages"]),
            },
        )
        return ChatResult(generations=[ChatGeneration(message=ai_message)])


def build_chat_model(
    *,
    provider: str,
    model_name: str,
    api_key: str | None = None,
    base_url: str | None = None,
    temperature: float = 0.0,
    token_callback: Callable[[str], None] | None = None,
) -> BaseChatModel:
    norm = (provider or DEFAULT_PROVIDER).lower().strip()
    if norm not in SUPPORTED_PROVIDERS:
        raise ValueError(
            f"Unsupported provider '{norm}'. Mnemos AI is local-first and supports: "
            f"{', '.join(SUPPORTED_PROVIDERS.keys())}."
        )

    resolved_url = resolve_provider_base_url(norm, base_url)
    if not resolved_url:
        raise ValueError(
            f"Provider '{norm}' requires a configured base URL "
            "(for example EMBEDROUTE_URL for embedroute)."
        )

    resolved_key = api_key or (settings.embedroute_api_key if norm == "embedroute" else None) or "not-required"

    return OpenAICompatibleChatModel(
        model_name=model_name,
        base_url=resolved_url,
        api_key=resolved_key,
        temperature=temperature,
        timeout_seconds=settings.llm_timeout_seconds,
        token_callback=token_callback,
    )
