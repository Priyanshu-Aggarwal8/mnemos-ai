import asyncio
import json
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

import models
import schemas
from auth_utils import decrypt_api_key, encrypt_api_key
from config import settings
from database import get_db
from mcp_client import McpClientError, build_mcp_client
from security import require_organization

router = APIRouter(prefix="/mcp", tags=["MCP Servers"])


def _safe_json_loads(raw: str | None, fallback):
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return fallback


def _server_to_response(
    server: models.McpServer,
    bound_agents: list[models.AgentDefinition] | None = None,
) -> schemas.McpServerResponse:
    return schemas.McpServerResponse(
        id=server.id,
        name=server.name,
        transport=server.transport,
        endpoint_url=server.endpoint_url,
        command=server.command,
        args=_safe_json_loads(server.args_json, []),
        has_auth_header=bool(server.auth_header_encrypted),
        status=server.status or "pending",
        last_error=server.last_error,
        discovered_tools=_safe_json_loads(server.discovered_tools_json, []),
        requires_approval=bool(server.requires_approval),
        bound_agents=[schemas.BoundAgentSummary(id=a.id, name=a.name) for a in (bound_agents or [])],
        created_at=server.created_at,
    )


def _make_client_for_server(server: models.McpServer):
    auth_header = None
    if server.auth_header_encrypted:
        auth_header = decrypt_api_key(server.auth_header_encrypted)
    return build_mcp_client(
        transport=server.transport,
        endpoint_url=server.endpoint_url,
        auth_header=auth_header,
        command=server.command,
        args=_safe_json_loads(server.args_json, []),
        timeout_seconds=settings.mcp_timeout_seconds,
        allow_stdio=settings.allow_mcp_stdio,
        allow_private_urls=settings.allow_mcp_private_urls,
    )


MCP_REGISTRY_URL = "https://registry.modelcontextprotocol.io/v0.1/servers"


@router.get("/registry")
async def discover_mcp_registry(
    search: str = Query(default="", max_length=120),
    limit: int = Query(default=48, ge=1, le=100),
    cursor: str = Query(default="", max_length=200),
    current_user: models.User = Depends(require_organization),
):
    """Query the official MCP Registry for unique latest public streamable-http servers."""
    params: dict[str, str | int] = {"limit": limit}
    trimmed = search.strip()
    if len(trimmed) >= 3:
        params["search"] = trimmed
    if cursor.strip():
        params["cursor"] = cursor.strip()

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(MCP_REGISTRY_URL, params=params)
            resp.raise_for_status()
            payload = resp.json()
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Could not reach the official MCP Registry: {exc}",
        )

    raw_items = payload.get("servers") or []
    by_name: dict[str, dict] = {}
    seen_urls: set[str] = set()
    for item in raw_items:
        srv = item.get("server") or {}
        remotes = srv.get("remotes") or []
        http_remote = next(
            (
                r for r in remotes
                if isinstance(r, dict)
                and str(r.get("type", "")).lower() in ("streamable-http", "sse", "http")
                and r.get("url")
            ),
            None,
        )
        if not http_remote:
            continue
        url = str(http_remote["url"]).strip()
        name = str(srv.get("name", "")).strip() or url
        meta = (item.get("_meta") or {}).get("io.modelcontextprotocol.registry/official") or {}
        is_latest = bool(meta.get("isLatest", True))

        existing = by_name.get(name)
        if existing and existing["is_latest"] and not is_latest:
            continue
        if not existing and url in seen_urls:
            continue

        seen_urls.add(url)
        by_name[name] = {
            "name": name,
            "title": srv.get("title") or name,
            "description": srv.get("description") or "",
            "version": srv.get("version") or "latest",
            "endpoint_url": url,
            "transport": str(http_remote.get("type") or "streamable-http"),
            "website_url": srv.get("websiteUrl") or "",
            "status": meta.get("status") or "active",
            "is_latest": is_latest,
        }

    discovered = list(by_name.values())
    metadata = payload.get("metadata") or {}
    return {
        "servers": discovered,
        "next_cursor": metadata.get("nextCursor") or None,
        "source": MCP_REGISTRY_URL,
    }


@router.get("/servers", response_model=list[schemas.McpServerResponse])
async def list_mcp_servers(
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.McpServer).where(models.McpServer.org_id == current_user.org_id)
    result = await db.execute(stmt)
    servers = result.scalars().all()
    if not servers:
        return []

    server_ids = [s.id for s in servers]
    bound_stmt = (
        select(models.AgentMcpBinding.server_id, models.AgentDefinition)
        .join(
            models.AgentDefinition,
            models.AgentDefinition.id == models.AgentMcpBinding.agent_id,
        )
        .where(
            models.AgentMcpBinding.server_id.in_(server_ids),
            models.AgentDefinition.org_id == current_user.org_id,
        )
    )
    bound_result = await db.execute(bound_stmt)
    agents_by_server: dict[UUID, list[models.AgentDefinition]] = {sid: [] for sid in server_ids}
    for sid, agent in bound_result.all():
        agents_by_server[sid].append(agent)

    return [_server_to_response(s, agents_by_server.get(s.id, [])) for s in servers]


@router.post("/servers", response_model=schemas.McpServerResponse)
async def create_mcp_server(
    payload: schemas.McpServerCreate,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    try:
        build_mcp_client(
            transport=payload.transport,
            endpoint_url=payload.endpoint_url,
            command=payload.command,
            args=payload.args,
            timeout_seconds=settings.mcp_timeout_seconds,
            allow_stdio=settings.allow_mcp_stdio,
            allow_private_urls=settings.allow_mcp_private_urls,
        )
    except McpClientError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    encrypted_auth = encrypt_api_key(payload.auth_header) if payload.auth_header else None
    server = models.McpServer(
        org_id=current_user.org_id,
        name=payload.name.strip(),
        transport=payload.transport.lower().strip(),
        endpoint_url=payload.endpoint_url.strip() if payload.endpoint_url else None,
        auth_header_encrypted=encrypted_auth,
        command=payload.command.strip() if payload.command else None,
        args_json=json.dumps(payload.args or []),
        requires_approval=bool(payload.requires_approval),
        status="pending",
    )
    db.add(server)
    await db.commit()
    await db.refresh(server)
    return _server_to_response(server)


@router.put("/servers/{server_id}", response_model=schemas.McpServerResponse)
async def update_mcp_server(
    server_id: UUID,
    payload: schemas.McpServerCreate,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.McpServer).where(
        models.McpServer.id == server_id,
        models.McpServer.org_id == current_user.org_id,
    )
    result = await db.execute(stmt)
    server = result.scalars().first()
    if not server:
        raise HTTPException(status_code=404, detail="MCP server not found.")

    try:
        build_mcp_client(
            transport=payload.transport,
            endpoint_url=payload.endpoint_url,
            command=payload.command,
            args=payload.args,
            timeout_seconds=settings.mcp_timeout_seconds,
            allow_stdio=settings.allow_mcp_stdio,
            allow_private_urls=settings.allow_mcp_private_urls,
        )
    except McpClientError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    server.name = payload.name.strip()
    server.transport = payload.transport.lower().strip()
    server.endpoint_url = payload.endpoint_url.strip() if payload.endpoint_url else None
    server.command = payload.command.strip() if payload.command else None
    server.args_json = json.dumps(payload.args or [])
    server.requires_approval = bool(payload.requires_approval)
    if payload.auth_header is not None:
        server.auth_header_encrypted = encrypt_api_key(payload.auth_header) if payload.auth_header else None

    await db.commit()
    await db.refresh(server)
    return _server_to_response(server)


@router.delete("/servers/{server_id}")
async def delete_mcp_server(
    server_id: UUID,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.McpServer).where(
        models.McpServer.id == server_id,
        models.McpServer.org_id == current_user.org_id,
    )
    result = await db.execute(stmt)
    server = result.scalars().first()
    if not server:
        raise HTTPException(status_code=404, detail="MCP server not found.")

    bound_stmt = (
        select(models.AgentDefinition.name)
        .join(
            models.AgentMcpBinding,
            models.AgentMcpBinding.agent_id == models.AgentDefinition.id,
        )
        .where(models.AgentMcpBinding.server_id == server.id)
    )
    bound_names = [row[0] for row in (await db.execute(bound_stmt)).all()]
    if bound_names:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot delete MCP server while bound to agent(s): {', '.join(bound_names)}.",
        )

    await db.execute(delete(models.AgentMcpBinding).where(models.AgentMcpBinding.server_id == server.id))
    await db.delete(server)
    await db.commit()
    return {"message": "MCP server deleted successfully."}


@router.post("/servers/{server_id}/discover", response_model=schemas.McpServerResponse)
async def discover_mcp_tools(
    server_id: UUID,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.McpServer).where(
        models.McpServer.id == server_id,
        models.McpServer.org_id == current_user.org_id,
    )
    result = await db.execute(stmt)
    server = result.scalars().first()
    if not server:
        raise HTTPException(status_code=404, detail="MCP server not found.")

    try:
        client = _make_client_for_server(server)
        _server_info, specs = await asyncio.to_thread(client.discover_tools)
        server.status = "active"
        server.last_error = None
        server.discovered_tools_json = json.dumps([t.to_dict() for t in specs])
    except McpClientError as exc:
        server.status = "error"
        server.last_error = str(exc)

    await db.commit()
    await db.refresh(server)
    return _server_to_response(server)


@router.post("/servers/{server_id}/call")
async def call_mcp_tool(
    server_id: UUID,
    payload: schemas.McpToolCallRequest,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.McpServer).where(
        models.McpServer.id == server_id,
        models.McpServer.org_id == current_user.org_id,
    )
    result = await db.execute(stmt)
    server = result.scalars().first()
    if not server:
        raise HTTPException(status_code=404, detail="MCP server not found.")

    try:
        client = _make_client_for_server(server)
        output = await asyncio.to_thread(client.call_tool, payload.tool_name, payload.arguments)
    except McpClientError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    return {"tool_name": payload.tool_name, "output": output}
