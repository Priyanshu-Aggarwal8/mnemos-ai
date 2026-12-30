"""Progressive skill loading so small local LLMs keep lean, focused context."""
from __future__ import annotations

from typing import Any


def match_skills(prompt: str, skills: list[dict[str, Any]], *, max_active: int = 3) -> list[dict[str, Any]]:
    """Select enabled skills whose trigger keywords match the active user prompt."""
    lowered = (prompt or "").lower()
    if not lowered or not skills:
        return []

    scored: list[tuple[int, dict[str, Any]]] = []
    for sk in skills:
        if not sk.get("enabled", True):
            continue
        raw_triggers = str(sk.get("trigger_keywords") or "")
        tokens = [t.strip().lower() for t in raw_triggers.replace(";", ",").split(",") if t.strip()]
        if not tokens:
            # No keywords => always-on skill
            scored.append((1, sk))
            continue
        hits = sum(1 for tok in tokens if tok in lowered)
        if hits > 0:
            scored.append((hits + 1, sk))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in scored[:max_active]]


def format_skills_block(active_skills: list[dict[str, Any]]) -> str:
    if not active_skills:
        return ""
    lines = ["Active Skills (follow these instructions when applicable):"]
    for sk in active_skills:
        name = sk.get("name") or "Skill"
        body = str(sk.get("instructions_md") or "").strip()
        if body:
            lines.append(f"### Skill: {name}\n{body}")
    return "\n\n".join(lines)
