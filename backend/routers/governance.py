"""Governance, usage ledger, provider discovery, and durable HITL approval endpoints."""
from __future__ import annotations

import json

import httpx
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

import models
from config import settings
from database import get_db
from llm_provider import SUPPORTED_PROVIDERS, resolve_provider_base_url
from security import require_organization, require_role

router = APIRouter(prefix="/governance", tags=["Governance"])


@router.get("/providers")
async def list_providers(
    current_user: models.User = Depends(require_organization),
):
    embedroute_status = "disabled"
    embedroute_models: list[str] = []
    if settings.embedroute_url:
        try:
            url = f"{settings.embedroute_url.rstrip('/')}/v1/models"
            async with httpx.AsyncClient(timeout=2.0) as client:
                resp = await client.get(url)
                if resp.status_code == 200:
                    embedroute_status = "online"
                    data = resp.json().get("data", [])
                    embedroute_models = [m.get("id") for m in data if isinstance(m, dict) and m.get("id")]
                else:
                    embedroute_status = f"http_{resp.status_code}"
        except httpx.HTTPError:
            embedroute_status = "offline"

    ollama_status = "disabled"
    ollama_models: list[str] = []
    if settings.ollama_base_url:
        try:
            url = f"{settings.ollama_base_url.rstrip('/')}/models"
            async with httpx.AsyncClient(timeout=1.5) as client:
                resp = await client.get(url)
                if resp.status_code == 200:
                    ollama_status = "online"
                    data = resp.json().get("data", [])
                    ollama_models = [m.get("id") for m in data if isinstance(m, dict) and m.get("id")]
                else:
                    ollama_status = f"http_{resp.status_code}"
        except httpx.HTTPError:
            ollama_status = "offline"

    providers = []
    for pid, meta in SUPPORTED_PROVIDERS.items():
        providers.append(
            {
                "id": pid,
                "label": meta["label"],
                "requires_api_key": False,
                "base_url": resolve_provider_base_url(pid),
                "suggested_models": (
                    embedroute_models if pid == "embedroute" and embedroute_models
                    else (ollama_models if pid == "ollama" and ollama_models else meta["suggested_models"])
                ),
            }
        )

    return {
        "providers": providers,
        "embedroute": {
            "url": settings.embedroute_url,
            "status": embedroute_status,
            "models": embedroute_models,
            "embedding_model": settings.embedroute_model,
            "dimensions": settings.embedroute_dimensions,
            "rerank_enabled": settings.embedroute_rerank_enabled,
            "routing_enabled": settings.embedroute_routing_enabled,
        },
        "ollama": {
            "url": settings.ollama_base_url,
            "status": ollama_status,
            "models": ollama_models,
        },
        "user_role": current_user.role or "owner",
    }


@router.get("/audit-logs")
async def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: models.User = Depends(require_role("owner", "admin", "builder")),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(models.AuditLog)
        .where(models.AuditLog.org_id == current_user.org_id)
        .order_by(desc(models.AuditLog.created_at))
        .limit(limit)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": str(r.id),
            "user_uid": r.user_uid,
            "action": r.action,
            "target_type": r.target_type,
            "target_id": r.target_id,
            "metadata": json.loads(r.metadata_json or "{}"),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.get("/usage")
async def get_usage_summary(
    limit: int = Query(default=100, ge=1, le=500),
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(models.UsageLedger)
        .where(models.UsageLedger.org_id == current_user.org_id)
        .order_by(desc(models.UsageLedger.created_at))
        .limit(limit)
    )
    rows = (await db.execute(stmt)).scalars().all()

    by_provider: dict[str, dict[str, float]] = {}
    latencies: list[float] = []
    completed = 0
    failed = 0
    for r in rows:
        prov = r.provider or "embedroute"
        bucket = by_provider.setdefault(prov, {"runs": 0, "prompt_chars": 0, "completion_chars": 0})
        bucket["runs"] += 1
        bucket["prompt_chars"] += int(r.prompt_chars or 0)
        bucket["completion_chars"] += int(r.completion_chars or 0)
        if r.status == "completed":
            completed += 1
        elif r.status == "failed":
            failed += 1
        if r.latency_ms:
            try:
                latencies.append(float(r.latency_ms))
            except ValueError:
                pass

    return {
        "total_runs": len(rows),
        "completed": completed,
        "failed": failed,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
        "by_provider": by_provider,
    }


@router.get("/approvals")
async def list_approvals(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(models.PendingApproval)
        .where(models.PendingApproval.org_id == current_user.org_id)
        .order_by(desc(models.PendingApproval.created_at))
        .limit(limit)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": r.id,
            "task_id": r.task_id,
            "tool_name": r.tool_name,
            "tool_id": r.tool_id,
            "risk_tier": r.risk_tier,
            "args_preview": r.args_preview,
            "status": r.status,
            "decided_by": r.decided_by,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "decided_at": r.decided_at.isoformat() if r.decided_at else None,
        }
        for r in rows
    ]
