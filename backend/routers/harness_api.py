"""Unified API router for Persistent Chat Sessions, Harness Runs/Spans Audit Chain, Skills, and Hooks."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import uuid
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

import models
import worker
from database import get_db
from harness.audit_chain import verify_chain
from security import require_organization

router = APIRouter(tags=["Harness & Observability"])


# ---------- Schemas ----------

class SessionCreate(BaseModel):
    id: Optional[str] = None
    agent_id: Optional[UUID] = None
    title: str = "New Session"


class SessionRename(BaseModel):
    title: str


class SkillUpsert(BaseModel):
    name: str
    description: str = ""
    trigger_keywords: str = ""
    instructions_md: str
    enabled: bool = True


class HookUpsert(BaseModel):
    name: str
    event: str = "before_model"
    hook_type: str = "redact_pii"
    config_json: str = "{}"
    priority: int = 100
    enabled: bool = True


# ---------- Persistent Chat Sessions ----------

@router.get("/sessions")
async def list_sessions(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(models.ChatSession)
        .where(models.ChatSession.org_id == current_user.org_id)
        .order_by(desc(models.ChatSession.updated_at))
        .limit(limit)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": r.id,
            "agent_id": str(r.agent_id) if r.agent_id else None,
            "title": r.title,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }
        for r in rows
    ]


@router.post("/sessions")
async def create_session(
    payload: SessionCreate,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    sid = (payload.id or str(uuid.uuid4())).strip()
    existing = await db.get(models.ChatSession, sid)
    if existing:
        if existing.org_id != current_user.org_id:
            raise HTTPException(status_code=403, detail="Session belongs to another organization.")
        return {
            "id": existing.id,
            "agent_id": str(existing.agent_id) if existing.agent_id else None,
            "title": existing.title,
        }

    if payload.agent_id:
        agent = await db.get(models.AgentDefinition, payload.agent_id)
        if not agent or agent.org_id != current_user.org_id:
            raise HTTPException(status_code=404, detail="Agent not found in your organization.")

    session = models.ChatSession(
        id=sid,
        org_id=current_user.org_id,
        agent_id=payload.agent_id,
        user_uid=current_user.uid,
        title=payload.title.strip() or "New Session",
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return {
        "id": session.id,
        "agent_id": str(session.agent_id) if session.agent_id else None,
        "title": session.title,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "updated_at": session.updated_at.isoformat() if session.updated_at else None,
    }


@router.get("/sessions/{session_id}")
async def get_session_with_messages(
    session_id: str,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    session = await db.get(models.ChatSession, session_id)
    if not session or session.org_id != current_user.org_id:
        raise HTTPException(status_code=404, detail="Session not found.")

    msg_stmt = (
        select(models.ChatMessage)
        .where(
            models.ChatMessage.session_id == session_id,
            models.ChatMessage.org_id == current_user.org_id,
        )
        .order_by(models.ChatMessage.created_at, desc(models.ChatMessage.role))
    )
    messages = (await db.execute(msg_stmt)).scalars().all()
    return {
        "id": session.id,
        "agent_id": str(session.agent_id) if session.agent_id else None,
        "title": session.title,
        "messages": [
            {
                "id": str(m.id),
                "role": m.role,
                "content": m.content,
                "citations": json.loads(m.citations_json or "[]"),
                "run_id": m.run_id,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in messages
        ],
    }


@router.patch("/sessions/{session_id}")
async def rename_session(
    session_id: str,
    payload: SessionRename,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    session = await db.get(models.ChatSession, session_id)
    if not session or session.org_id != current_user.org_id:
        raise HTTPException(status_code=404, detail="Session not found.")
    session.title = payload.title.strip() or session.title
    await db.commit()
    return {"id": session.id, "title": session.title}


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: str,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    session = await db.get(models.ChatSession, session_id)
    if not session or session.org_id != current_user.org_id:
        raise HTTPException(status_code=404, detail="Session not found.")
    await db.delete(session)
    await db.commit()
    return {"message": "Session deleted."}


# ---------- Runs & Hash-Chained Audit Spans ----------

@router.get("/runs")
async def list_runs(
    limit: int = Query(default=50, ge=1, le=200),
    status: str = Query(default=""),
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(models.AgentRun)
        .where(models.AgentRun.org_id == current_user.org_id)
        .order_by(desc(models.AgentRun.started_at))
        .limit(limit)
    )
    if status.strip():
        stmt = stmt.where(models.AgentRun.status == status.strip())
    rows = (await db.execute(stmt)).scalars().all()

    total = len(rows)
    completed = sum(1 for r in rows if r.status == "completed")
    halted = sum(1 for r in rows if r.status == "halted")
    failed = sum(1 for r in rows if r.status == "failed")
    latencies = [float(r.latency_ms) for r in rows if r.latency_ms]

    return {
        "summary": {
            "total": total,
            "completed": completed,
            "halted": halted,
            "failed": failed,
            "avg_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
        },
        "runs": [
            {
                "id": r.id,
                "session_id": r.session_id,
                "agent_id": str(r.agent_id) if r.agent_id else None,
                "task_id": r.task_id,
                "status": r.status,
                "loop_mode": r.loop_mode,
                "step_count": r.step_count,
                "tool_call_count": r.tool_call_count,
                "latency_ms": float(r.latency_ms) if r.latency_ms else None,
                "root_hash": r.root_hash,
                "error_message": r.error_message,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            }
            for r in rows
        ],
    }


@router.get("/runs/{run_id}")
async def get_run_detail(
    run_id: str,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    run = await db.get(models.AgentRun, run_id)
    if not run or run.org_id != current_user.org_id:
        raise HTTPException(status_code=404, detail="Run not found.")

    span_stmt = (
        select(models.RunSpan)
        .where(models.RunSpan.run_id == run_id, models.RunSpan.org_id == current_user.org_id)
        .order_by(models.RunSpan.seq)
    )
    spans = (await db.execute(span_stmt)).scalars().all()
    span_dicts = [
        {
            "id": s.id,
            "run_id": s.run_id,
            "parent_span_id": s.parent_span_id,
            "seq": s.seq,
            "span_type": s.span_type,
            "name": s.name,
            "status": s.status,
            "input_json": s.input_json,
            "output_json": s.output_json,
            "metadata_json": s.metadata_json,
            "latency_ms": float(s.latency_ms) if s.latency_ms else 0.0,
            "prev_hash": s.prev_hash,
            "span_hash": s.span_hash,
            "started_at": s.started_at.isoformat() if s.started_at else None,
            "finished_at": s.finished_at.isoformat() if s.finished_at else None,
        }
        for s in spans
    ]
    return {
        "run": {
            "id": run.id,
            "session_id": run.session_id,
            "agent_id": str(run.agent_id) if run.agent_id else None,
            "status": run.status,
            "loop_mode": run.loop_mode,
            "step_count": run.step_count,
            "tool_call_count": run.tool_call_count,
            "latency_ms": float(run.latency_ms) if run.latency_ms else None,
            "root_hash": run.root_hash,
            "error_message": run.error_message,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        },
        "spans": span_dicts,
        "integrity": verify_chain(span_dicts),
    }


@router.get("/runs/{run_id}/verify")
async def verify_run_chain(
    run_id: str,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    detail = await get_run_detail(run_id, current_user, db)
    return detail["integrity"]


# ---------- Progressive Skills CRUD ----------

@router.get("/skills")
async def list_skills(
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(models.AgentSkill)
        .where(models.AgentSkill.org_id == current_user.org_id)
        .order_by(desc(models.AgentSkill.created_at))
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": str(r.id),
            "name": r.name,
            "description": r.description,
            "trigger_keywords": r.trigger_keywords,
            "instructions_md": r.instructions_md,
            "enabled": bool(r.enabled),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/skills")
async def create_skill(
    payload: SkillUpsert,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    sk = models.AgentSkill(
        org_id=current_user.org_id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        trigger_keywords=payload.trigger_keywords.strip(),
        instructions_md=payload.instructions_md.strip(),
        enabled=bool(payload.enabled),
    )
    db.add(sk)
    await db.commit()
    await db.refresh(sk)
    return {
        "id": str(sk.id),
        "name": sk.name,
        "description": sk.description,
        "trigger_keywords": sk.trigger_keywords,
        "instructions_md": sk.instructions_md,
        "enabled": bool(sk.enabled),
    }


@router.delete("/skills/{skill_id}")
async def delete_skill(
    skill_id: UUID,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    sk = await db.get(models.AgentSkill, skill_id)
    if not sk or sk.org_id != current_user.org_id:
        raise HTTPException(status_code=404, detail="Skill not found.")
    await db.delete(sk)
    await db.commit()
    return {"message": "Skill deleted."}


# ---------- Lifecycle Hooks CRUD ----------

@router.get("/hooks")
async def list_hooks(
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(models.AgentHook)
        .where(models.AgentHook.org_id == current_user.org_id)
        .order_by(models.AgentHook.priority)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": str(r.id),
            "name": r.name,
            "event": r.event,
            "hook_type": r.hook_type,
            "config_json": r.config_json,
            "priority": r.priority,
            "enabled": bool(r.enabled),
        }
        for r in rows
    ]


@router.post("/hooks")
async def create_hook(
    payload: HookUpsert,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    hk = models.AgentHook(
        org_id=current_user.org_id,
        name=payload.name.strip(),
        event=payload.event.strip(),
        hook_type=payload.hook_type.strip(),
        config_json=payload.config_json or "{}",
        priority=int(payload.priority),
        enabled=bool(payload.enabled),
    )
    db.add(hk)
    await db.commit()
    await db.refresh(hk)
    return {
        "id": str(hk.id),
        "name": hk.name,
        "event": hk.event,
        "hook_type": hk.hook_type,
        "config_json": hk.config_json,
        "priority": hk.priority,
        "enabled": bool(hk.enabled),
    }


@router.delete("/hooks/{hook_id}")
async def delete_hook(
    hook_id: UUID,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    hk = await db.get(models.AgentHook, hook_id)
    if not hk or hk.org_id != current_user.org_id:
        raise HTTPException(status_code=404, detail="Hook not found.")
    await db.delete(hk)
    await db.commit()
    return {"message": "Hook deleted."}


# ---------- Scheduled / Webhook Triggers ----------

class TriggerCreate(BaseModel):
    agent_id: UUID
    name: str
    trigger_type: str = "webhook"  # webhook | cron
    cron_expr: Optional[str] = None
    default_prompt: str = "Run scheduled agent check."
    enabled: bool = True


class TriggerToggle(BaseModel):
    enabled: bool


def _verify_webhook_signature(secret: str, body: bytes, signature: str | None) -> bool:
    if not signature:
        return False
    provided = signature.strip()
    if provided.lower().startswith("sha256="):
        provided = provided[7:].strip()
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, provided)


def _trigger_to_dict(t: models.AgentTrigger) -> dict:
    return {
        "id": str(t.id),
        "agent_id": str(t.agent_id),
        "name": t.name,
        "trigger_type": t.trigger_type,
        "cron_expr": t.cron_expr,
        "secret_hmac": t.secret_hmac,
        "default_prompt": t.default_prompt,
        "enabled": bool(t.enabled),
        "webhook_path": f"/webhooks/{t.id}",
        "last_run_at": t.last_run_at.isoformat() if t.last_run_at else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


@router.get("/triggers")
async def list_triggers(
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(models.AgentTrigger)
        .where(models.AgentTrigger.org_id == current_user.org_id)
        .order_by(desc(models.AgentTrigger.created_at))
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [_trigger_to_dict(r) for r in rows]


@router.post("/triggers")
async def create_trigger(
    payload: TriggerCreate,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    agent = await db.get(models.AgentDefinition, payload.agent_id)
    if not agent or agent.org_id != current_user.org_id:
        raise HTTPException(status_code=404, detail="Agent not found.")

    ttype = payload.trigger_type.lower().strip()
    if ttype not in ("webhook", "cron"):
        raise HTTPException(status_code=400, detail="trigger_type must be 'webhook' or 'cron'.")

    trig = models.AgentTrigger(
        org_id=current_user.org_id,
        agent_id=payload.agent_id,
        name=payload.name.strip() or "Agent Trigger",
        trigger_type=ttype,
        cron_expr=payload.cron_expr.strip() if payload.cron_expr else None,
        secret_hmac=secrets.token_hex(24),
        default_prompt=payload.default_prompt.strip() or "Run scheduled agent check.",
        enabled=bool(payload.enabled),
    )
    db.add(trig)
    await db.commit()
    await db.refresh(trig)
    return _trigger_to_dict(trig)


@router.patch("/triggers/{trigger_id}")
async def toggle_trigger(
    trigger_id: UUID,
    payload: TriggerToggle,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    trig = await db.get(models.AgentTrigger, trigger_id)
    if not trig or trig.org_id != current_user.org_id:
        raise HTTPException(status_code=404, detail="Trigger not found.")
    trig.enabled = bool(payload.enabled)
    await db.commit()
    await db.refresh(trig)
    return _trigger_to_dict(trig)


@router.delete("/triggers/{trigger_id}")
async def delete_trigger(
    trigger_id: UUID,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    trig = await db.get(models.AgentTrigger, trigger_id)
    if not trig or trig.org_id != current_user.org_id:
        raise HTTPException(status_code=404, detail="Trigger not found.")
    await db.delete(trig)
    await db.commit()
    return {"message": "Trigger deleted."}


@router.post("/webhooks/{trigger_id}")
async def receive_webhook(
    trigger_id: UUID,
    request: Request,
    x_mnemos_signature: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
):
    trig = await db.get(models.AgentTrigger, trigger_id)
    if not trig or not trig.enabled:
        raise HTTPException(status_code=404, detail="Trigger not found or disabled.")

    raw_body = await request.body()
    if not _verify_webhook_signature(trig.secret_hmac, raw_body, x_mnemos_signature):
        raise HTTPException(status_code=401, detail="Invalid X-Mnemos-Signature HMAC digest.")

    prompt = trig.default_prompt
    if raw_body:
        try:
            body_json = json.loads(raw_body.decode("utf-8"))
            if isinstance(body_json, dict) and body_json.get("prompt"):
                prompt = str(body_json["prompt"])
            elif isinstance(body_json, dict) and body_json.get("payload") is not None:
                prompt = f"{trig.default_prompt}\n\nPayload:\n{json.dumps(body_json['payload'], indent=2)[:2000]}"
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass

    session_id = f"webhook-{trigger_id}-{uuid.uuid4().hex[:8]}"
    task = worker.execute_agent.delay(
        prompt=prompt,
        org_id=str(trig.org_id),
        session_id=session_id,
        agent_id=str(trig.agent_id),
    )
    import redis.asyncio as aioredis
    from config import settings
    r_cli = aioredis.from_url(settings.normalized_redis_url)
    try:
        await r_cli.set(f"task_org:{task.id}", str(trig.org_id), ex=3600)
    finally:
        await r_cli.aclose()
    trig.last_run_at = datetime.now(timezone.utc)
    await db.commit()

    return {
        "status": "queued",
        "trigger_id": str(trig.id),
        "task_id": task.id,
        "session_id": session_id,
    }
