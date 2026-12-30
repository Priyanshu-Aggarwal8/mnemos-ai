"""Governance, usage ledger, provider discovery, and durable HITL approval endpoints."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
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


class OllamaPullRequest(BaseModel):
    model: str


class EmbedRouteLoadRequest(BaseModel):
    model_id: str
    precision: str = "q4_k"


@router.post("/ollama/pull")
async def pull_ollama_model(
    payload: OllamaPullRequest,
    current_user: models.User = Depends(require_role("owner", "admin")),
):
    """Pull a quantized open-source model into the local Ollama runtime."""
    model_name = payload.model.strip()
    if not model_name or len(model_name) > 120:
        raise HTTPException(status_code=400, detail="Valid Ollama model name is required.")

    base = (settings.ollama_base_url or "http://127.0.0.1:11434/v1").rstrip("/")
    native_base = base[:-3] if base.endswith("/v1") else base
    url = f"{native_base}/api/pull"

    try:
        async with httpx.AsyncClient(timeout=180.0) as client:
            resp = await client.post(url, json={"name": model_name, "stream": False})
            if resp.status_code >= 400:
                raise HTTPException(status_code=502, detail=f"Ollama returned HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Ollama runtime unreachable at {native_base}: {exc}")

    return {"model": model_name, "status": data.get("status", "success"), "raw": data}


@router.get("/embedroute/local-models")
async def list_embedroute_local_models(
    current_user: models.User = Depends(require_organization),
):
    """List local model folders available for hot-loading into EmbedRoute."""
    root = Path(settings.embedroute_models_dir)
    if not root.exists() or not root.is_dir():
        return {"models_dir": str(root), "exists": False, "models": []}

    found = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        onnx_files = list(child.rglob("*.onnx"))
        gguf_files = list(child.rglob("*.gguf"))
        found.append(
            {
                "id": child.name,
                "path": str(child),
                "has_onnx": len(onnx_files) > 0,
                "has_gguf": len(gguf_files) > 0,
            }
        )
    return {"models_dir": str(root), "exists": True, "models": found}


@router.post("/embedroute/load")
async def load_embedroute_model(
    payload: EmbedRouteLoadRequest,
    current_user: models.User = Depends(require_role("owner", "admin")),
):
    """Hot-load a local model folder into EmbedRoute with the requested precision hint."""
    if not settings.embedroute_url:
        raise HTTPException(status_code=400, detail="EMBEDROUTE_URL is not configured.")

    model_id = payload.model_id.strip()
    if not model_id or "/" in model_id or "\\" in model_id or ".." in model_id:
        raise HTTPException(status_code=400, detail="Invalid model_id.")

    root = Path(settings.embedroute_models_dir).resolve()
    target_dir = (root / model_id).resolve()
    if not str(target_dir).startswith(str(root)) or not target_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Model folder '{model_id}' not found in {root}.")

    # Pick preferred weight file matching precision if available
    prec = payload.precision.lower().strip()
    candidates = sorted(
        list(target_dir.rglob("*.safetensors"))
        + list(target_dir.rglob("*.onnx"))
        + list(target_dir.rglob("*.gguf"))
    )
    if not candidates:
        raise HTTPException(status_code=400, detail=f"No .safetensors, .onnx, or .gguf weight file found inside '{model_id}'.")

    chosen = next(
        (p for p in candidates if prec in p.name.lower()),
        candidates[0],
    )
    vocab = next((p for p in target_dir.rglob("tokenizer.json")), None) or next(
        (p for p in target_dir.rglob("vocab.txt")), None
    )
    cfg = next((p for p in target_dir.rglob("config.json")), None)

    spec: dict[str, Any] = {"id": model_id, "model_path": str(chosen)}
    if prec in ("f32", "f16", "f16_hw", "i8", "i4", "q4_k"):
        spec["precision"] = prec
    if vocab:
        spec["vocab_path"] = str(vocab)
    if cfg:
        spec["config_path"] = str(cfg)

    url = f"{settings.embedroute_url.rstrip('/')}/v1/models/load"
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(url, json=spec)
            if resp.status_code >= 400:
                raise HTTPException(status_code=502, detail=f"EmbedRoute HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json() if resp.content else {"status": "loaded"}
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach EmbedRoute at {url}: {exc}")

    return {"model_id": model_id, "precision": prec, "weight_file": chosen.name, "result": data}
