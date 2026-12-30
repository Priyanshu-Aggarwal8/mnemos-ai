"""Human-in-the-loop approval for sensitive tool execution."""
from __future__ import annotations

import json
import uuid

import redis

from config import settings

redis_client = redis.from_url(settings.redis_url)
APPROVAL_TIMEOUT_SECONDS = 300


def _owner_key(approval_id: str) -> str:
    return f"approval_owner:{approval_id}"


def _queue_key(approval_id: str) -> str:
    return f"approval_response:{approval_id}"


def _persist_approval_created(
    approval_id: str,
    org_id: str,
    task_id: str,
    tool_name: str,
    tool_id: str,
    risk_tier: str,
    args_preview: str,
) -> None:
    try:
        import psycopg
        sync_db_url = settings.database_url.replace("+asyncpg", "")
        with psycopg.connect(sync_db_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO pending_approvals
                        (id, org_id, task_id, tool_name, tool_id, risk_tier, args_preview, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending')
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (approval_id, org_id, task_id, tool_name, tool_id, risk_tier, args_preview[:500]),
                )
    except Exception:
        # Keep Redis fast-path working even if DB is unavailable in unit tests
        pass


def _persist_approval_decision(approval_id: str, status: str, decided_by: str | None) -> None:
    try:
        import psycopg
        sync_db_url = settings.database_url.replace("+asyncpg", "")
        with psycopg.connect(sync_db_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE pending_approvals
                    SET status = %s, decided_by = %s, decided_at = NOW()
                    WHERE id = %s
                    """,
                    (status, decided_by, approval_id),
                )
    except Exception:
        pass


def request_tool_approval(
    task_id: str,
    channel_name: str,
    tool_name: str,
    tool_id: str,
    risk_tier: str,
    args_preview: str,
    org_id: str,
) -> tuple[str, bool]:
    """Publish approval request scoped to org_id and block until user responds."""
    approval_id = str(uuid.uuid4())
    redis_client.set(_owner_key(approval_id), str(org_id), ex=APPROVAL_TIMEOUT_SECONDS)
    _persist_approval_created(approval_id, str(org_id), task_id, tool_name, tool_id, risk_tier, args_preview)
    redis_client.publish(
        channel_name,
        json.dumps(
            {
                "status": "approval_required",
                "approval_id": approval_id,
                "task_id": task_id,
                "tool_name": tool_name,
                "tool_id": tool_id,
                "risk_tier": risk_tier,
                "args_preview": args_preview[:500],
                "message": (
                    f"Human approval required before running tool '{tool_name}' "
                    f"({risk_tier} risk)."
                ),
            }
        ),
    )

    response = redis_client.brpop(_queue_key(approval_id), timeout=APPROVAL_TIMEOUT_SECONDS)
    redis_client.delete(_owner_key(approval_id))
    if not response:
        _persist_approval_decision(approval_id, "expired", None)
        return approval_id, False

    try:
        decision = json.loads(response[1])
    except (json.JSONDecodeError, TypeError):
        _persist_approval_decision(approval_id, "expired", None)
        return approval_id, False

    approved = bool(decision.get("approved"))
    _persist_approval_decision(approval_id, "approved" if approved else "denied", decision.get("user_id"))
    return approval_id, approved


def submit_approval_decision(
    approval_id: str,
    approved: bool,
    user_id: str,
    org_id: str,
) -> bool:
    """Record approval only if approval_id exists and belongs to org_id."""
    raw_owner = redis_client.get(_owner_key(approval_id))
    if not raw_owner:
        return False
    owner_org = raw_owner.decode("utf-8") if isinstance(raw_owner, bytes) else str(raw_owner)
    if owner_org != str(org_id):
        return False

    queue_key = _queue_key(approval_id)
    payload = json.dumps({"approved": approved, "user_id": user_id})
    redis_client.lpush(queue_key, payload)
    redis_client.expire(queue_key, APPROVAL_TIMEOUT_SECONDS)
    redis_client.delete(_owner_key(approval_id))
    return True
