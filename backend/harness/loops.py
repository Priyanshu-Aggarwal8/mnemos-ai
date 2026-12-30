"""Controlled execution loop guards with doom-loop & budget detection."""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Callable


class LoopGuardTripped(RuntimeError):
    def __init__(self, reason: str, code: str = "loop_limit") -> None:
        super().__init__(reason)
        self.reason = reason
        self.code = code


class LoopGuard:
    """Bounds agent reasoning cycles, tool calls, wall time, cancellation, and repeated failing calls."""

    def __init__(
        self,
        *,
        loop_mode: str = "react",
        max_iterations: int = 8,
        max_tool_calls: int = 12,
        max_wall_time_s: float = 90.0,
        doom_loop_threshold: int = 2,
        cancel_check: Callable[[], bool] | None = None,
    ) -> None:
        self.loop_mode = loop_mode if loop_mode in ("react", "plan_execute", "reflect") else "react"
        self.max_iterations = max(1, int(max_iterations))
        self.max_tool_calls = max(0, int(max_tool_calls))
        self.max_wall_time_s = max(5.0, float(max_wall_time_s))
        self.doom_loop_threshold = max(2, int(doom_loop_threshold))
        self.cancel_check = cancel_check
        self.started_at = time.monotonic()
        self.iterations = 0
        self.tool_calls = 0
        self._last_sig: str | None = None
        self._repeat_count = 0

    def check_cancelled(self) -> None:
        if self.cancel_check and self.cancel_check():
            raise LoopGuardTripped("Run cancelled by user.", code="cancelled")

    def check_step(self) -> None:
        self.check_cancelled()
        self.iterations += 1
        elapsed = time.monotonic() - self.started_at
        if elapsed > self.max_wall_time_s:
            raise LoopGuardTripped(
                f"Halted after {elapsed:.1f}s (exceeded max_wall_time_s={self.max_wall_time_s}).",
                code="wall_time",
            )
        if self.iterations > self.max_iterations:
            raise LoopGuardTripped(
                f"Halted after {self.iterations - 1} steps (exceeded max_iterations={self.max_iterations}).",
                code="max_iterations",
            )

    def check_tool_call(self, tool_name: str, args: Any) -> None:
        self.check_cancelled()
        self.tool_calls += 1
        if self.tool_calls > self.max_tool_calls:
            raise LoopGuardTripped(
                f"Halted after {self.tool_calls - 1} tool calls (exceeded max_tool_calls={self.max_tool_calls}).",
                code="max_tool_calls",
            )
        sig_payload = f"{tool_name}:{json.dumps(args, sort_keys=True, default=str)}"
        sig = hashlib.sha256(sig_payload.encode("utf-8")).hexdigest()[:16]
        if sig == self._last_sig:
            self._repeat_count += 1
        else:
            self._last_sig = sig
            self._repeat_count = 1
        if self._repeat_count >= self.doom_loop_threshold:
            raise LoopGuardTripped(
                f"Doom-loop guard halted repeated identical call to '{tool_name}'.",
                code="doom_loop",
            )

    def snapshot(self) -> dict[str, Any]:
        return {
            "loop_mode": self.loop_mode,
            "iterations": self.iterations,
            "tool_calls": self.tool_calls,
            "max_iterations": self.max_iterations,
            "max_tool_calls": self.max_tool_calls,
            "elapsed_ms": round((time.monotonic() - self.started_at) * 1000, 1),
        }
