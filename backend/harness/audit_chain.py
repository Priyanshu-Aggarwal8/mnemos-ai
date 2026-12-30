"""Tamper-evident SHA-256 hash-chained span recorder (LangGraph-style audit chain)."""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

GENESIS_HASH = "GENESIS"


def _canonical_json(value: Any) -> str:
    if value is None:
        return "{}"
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    except TypeError:
        return json.dumps({"raw": str(value)}, sort_keys=True)


def compute_span_hash(
    *,
    prev_hash: str,
    seq: int,
    span_type: str,
    name: str,
    input_json: str,
    output_json: str,
    started_at_iso: str,
) -> str:
    payload = "|".join(
        [
            prev_hash,
            str(seq),
            span_type,
            name,
            input_json,
            output_json,
            started_at_iso,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class RecordedSpan:
    id: str
    run_id: str
    org_id: str
    seq: int
    span_type: str
    name: str
    status: str
    input_json: str
    output_json: str
    metadata_json: str
    latency_ms: float
    prev_hash: str
    span_hash: str
    started_at: str
    finished_at: str
    parent_span_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "run_id": self.run_id,
            "org_id": self.org_id,
            "parent_span_id": self.parent_span_id,
            "seq": self.seq,
            "span_type": self.span_type,
            "name": self.name,
            "status": self.status,
            "input_json": self.input_json,
            "output_json": self.output_json,
            "metadata_json": self.metadata_json,
            "latency_ms": round(self.latency_ms, 2),
            "prev_hash": self.prev_hash,
            "span_hash": self.span_hash,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


class AuditChainRecorder:
    """Appends immutable SHA-256 linked spans for a single agent run."""

    def __init__(
        self,
        *,
        run_id: str,
        org_id: str,
        emit_fn: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.run_id = run_id
        self.org_id = org_id
        self.emit_fn = emit_fn
        self.spans: list[RecordedSpan] = []
        self._prev_hash = GENESIS_HASH

    @property
    def root_hash(self) -> str:
        return self._prev_hash

    def record(
        self,
        *,
        span_type: str,
        name: str,
        status: str = "ok",
        input_data: Any = None,
        output_data: Any = None,
        metadata: dict[str, Any] | None = None,
        latency_ms: float = 0.0,
        parent_span_id: str | None = None,
        started_at: datetime | None = None,
    ) -> RecordedSpan:
        now = datetime.now(timezone.utc)
        start_dt = started_at or now
        start_iso = start_dt.isoformat()
        finish_iso = now.isoformat()
        seq = len(self.spans)
        in_json = _canonical_json(input_data)
        out_json = _canonical_json(output_data)
        meta_json = _canonical_json(metadata or {})
        span_hash = compute_span_hash(
            prev_hash=self._prev_hash,
            seq=seq,
            span_type=span_type,
            name=name,
            input_json=in_json,
            output_json=out_json,
            started_at_iso=start_iso,
        )
        span = RecordedSpan(
            id=str(uuid.uuid4()),
            run_id=self.run_id,
            org_id=self.org_id,
            parent_span_id=parent_span_id,
            seq=seq,
            span_type=span_type,
            name=name,
            status=status,
            input_json=in_json,
            output_json=out_json,
            metadata_json=meta_json,
            latency_ms=latency_ms,
            prev_hash=self._prev_hash,
            span_hash=span_hash,
            started_at=start_iso,
            finished_at=finish_iso,
        )
        self._prev_hash = span_hash
        self.spans.append(span)
        if self.emit_fn:
            try:
                self.emit_fn(span.to_dict())
            except Exception:
                pass
        return span


def verify_chain(spans: list[dict[str, Any]]) -> dict[str, Any]:
    """Recompute every SHA-256 link in sequence order and report integrity."""
    ordered = sorted(spans, key=lambda s: int(s.get("seq", 0)))
    expected_prev = GENESIS_HASH
    for idx, sp in enumerate(ordered):
        seq = int(sp.get("seq", idx))
        if sp.get("prev_hash") != expected_prev:
            return {
                "valid": False,
                "verified_spans": idx,
                "total_spans": len(ordered),
                "broken_at_seq": seq,
                "reason": "prev_hash mismatch",
            }
        recomputed = compute_span_hash(
            prev_hash=expected_prev,
            seq=seq,
            span_type=str(sp.get("span_type", "")),
            name=str(sp.get("name", "")),
            input_json=str(sp.get("input_json") or "{}"),
            output_json=str(sp.get("output_json") or "{}"),
            started_at_iso=str(sp.get("started_at", "")),
        )
        if sp.get("span_hash") != recomputed:
            return {
                "valid": False,
                "verified_spans": idx,
                "total_spans": len(ordered),
                "broken_at_seq": seq,
                "reason": "span_hash tampered",
            }
        expected_prev = recomputed

    return {
        "valid": True,
        "verified_spans": len(ordered),
        "total_spans": len(ordered),
        "root_hash": expected_prev if ordered else GENESIS_HASH,
        "broken_at_seq": None,
        "reason": None,
    }
