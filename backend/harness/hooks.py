"""Deterministic lifecycle hooks for the Mnemos AI Agent Harness."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SECRET_RE = re.compile(r"\b(?:sk-|nvapi-|ghp_|AIza)[A-Za-z0-9_-]{12,}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


def redact_sensitive_text(text: str) -> tuple[str, int]:
    count = 0
    for pattern, label in (
        (_SECRET_RE, "[REDACTED_SECRET]"),
        (_EMAIL_RE, "[REDACTED_EMAIL]"),
        (_SSN_RE, "[REDACTED_ID]"),
    ):
        text, n = pattern.subn(label, text)
        count += n
    return text, count


@dataclass
class HookContext:
    event: str
    text: str = ""
    tool_name: str | None = None
    tool_args: dict[str, Any] = field(default_factory=dict)
    blocked: bool = False
    block_reason: str | None = None
    modifications: list[str] = field(default_factory=list)


def _safe_cfg(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def run_hook_pipeline(
    ctx: HookContext,
    hooks: list[dict[str, Any]],
) -> HookContext:
    """Execute enabled hooks matching `ctx.event` in priority order."""
    matching = sorted(
        (h for h in hooks if h.get("enabled", True) and h.get("event") == ctx.event),
        key=lambda h: int(h.get("priority", 100)),
    )
    for hook in matching:
        htype = str(hook.get("hook_type") or "").lower().strip()
        hname = str(hook.get("name") or htype)
        cfg = _safe_cfg(hook.get("config_json"))

        if htype == "redact_pii" and ctx.text:
            redacted, n = redact_sensitive_text(ctx.text)
            if n > 0:
                ctx.text = redacted
                ctx.modifications.append(f"{hname}: redacted {n} item(s)")

        elif htype == "block_keywords" and ctx.text:
            words = [str(w).strip().lower() for w in (cfg.get("keywords") or []) if str(w).strip()]
            lowered = ctx.text.lower()
            hit = next((w for w in words if w in lowered), None)
            if hit:
                ctx.blocked = True
                ctx.block_reason = f"Blocked by hook '{hname}' (matched keyword '{hit}')."
                ctx.modifications.append(ctx.block_reason)
                break

        elif htype == "output_guardrail" and ctx.text:
            max_chars = int(cfg.get("max_chars") or 0)
            if max_chars > 0 and len(ctx.text) > max_chars:
                ctx.text = ctx.text[:max_chars].rstrip() + "…"
                ctx.modifications.append(f"{hname}: truncated to {max_chars} chars")

    return ctx
