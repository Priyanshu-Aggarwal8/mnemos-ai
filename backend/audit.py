"""Helpers for recording immutable organization audit log entries."""
from __future__ import annotations

import json
import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

import models

logger = logging.getLogger(__name__)


async def record_audit_event(
    db: AsyncSession,
    *,
    org_id: UUID,
    user_uid: str | None,
    action: str,
    target_type: str,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    try:
        entry = models.AuditLog(
            org_id=org_id,
            user_uid=user_uid,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            metadata_json=json.dumps(metadata or {}),
        )
        db.add(entry)
    except Exception as exc:
        logger.warning("Failed to queue audit log event %s: %s", action, exc)
