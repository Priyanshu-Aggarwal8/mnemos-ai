import json
import secrets
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends, HTTPException, Query
import redis.asyncio as aioredis
from config import settings
import worker
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from database import get_db
import models
import schemas
from security import require_organization
from agent_tool_bindings import (
    sync_agent_tool_bindings,
    get_tool_ids_for_agent,
    sync_agent_mcp_bindings,
    get_mcp_server_ids_for_agent,
)

from tool_approval import submit_approval_decision

WS_TICKET_TTL_SECONDS = 120

router = APIRouter(
    prefix="/agents",
    tags=["Agents"]
)


def _agent_to_response(
    agent: models.AgentDefinition,
    tool_ids: list,
    mcp_server_ids: list | None = None,
) -> schemas.AgentDefinitionResponse:
    return schemas.AgentDefinitionResponse(
        id=agent.id,
        name=agent.name,
        purpose=agent.purpose,
        system_prompt=agent.system_prompt,
        provider=agent.provider or "embedroute",
        model_name=agent.model_name,
        base_url=agent.base_url,
        graph_json=agent.graph_json,
        harness_config_json=agent.harness_config_json or "{}",
        tool_ids=tool_ids,
        mcp_server_ids=mcp_server_ids or [],
        created_at=agent.created_at,
    )


@router.post("", response_model=schemas.AgentDefinitionResponse)
async def create_agent_definition(
    agent: schemas.AgentDefinitionCreate,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    db_agent = models.AgentDefinition(
        org_id=current_user.org_id,
        name=agent.name.strip(),
        purpose=agent.purpose.strip(),
        system_prompt=agent.system_prompt.strip(),
        provider=(agent.provider or "embedroute").lower().strip(),
        model_name=agent.model_name.strip() or "Qwen2.5-0.5B-Instruct",
        base_url=agent.base_url.strip() if agent.base_url else None,
        graph_json=agent.graph_json,
        harness_config_json=agent.harness_config_json or "{}",
    )
    db.add(db_agent)
    await db.flush()

    await sync_agent_tool_bindings(
        db, db_agent.id, current_user.org_id, agent.tool_ids
    )
    await sync_agent_mcp_bindings(
        db, db_agent.id, current_user.org_id, agent.mcp_server_ids
    )

    await db.commit()
    await db.refresh(db_agent)
    tool_ids = await get_tool_ids_for_agent(db, db_agent.id)
    mcp_server_ids = await get_mcp_server_ids_for_agent(db, db_agent.id)
    return _agent_to_response(db_agent, tool_ids, mcp_server_ids)


@router.get("", response_model=list[schemas.AgentDefinitionResponse])
async def list_agent_definitions(
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.AgentDefinition).where(
        models.AgentDefinition.org_id == current_user.org_id
    )
    result = await db.execute(stmt)
    agents = result.scalars().all()
    if not agents:
        return []

    agent_ids = [a.id for a in agents]
    bind_stmt = select(
        models.AgentToolBinding.agent_id,
        models.AgentToolBinding.tool_id,
    ).where(models.AgentToolBinding.agent_id.in_(agent_ids))
    bind_result = await db.execute(bind_stmt)
    tools_by_agent: dict[UUID, list[UUID]] = {aid: [] for aid in agent_ids}
    for agent_id, tool_id in bind_result.all():
        tools_by_agent[agent_id].append(tool_id)

    mcp_bind_stmt = select(
        models.AgentMcpBinding.agent_id,
        models.AgentMcpBinding.server_id,
    ).where(models.AgentMcpBinding.agent_id.in_(agent_ids))
    mcp_bind_result = await db.execute(mcp_bind_stmt)
    mcp_by_agent: dict[UUID, list[UUID]] = {aid: [] for aid in agent_ids}
    for agent_id, server_id in mcp_bind_result.all():
        mcp_by_agent[agent_id].append(server_id)

    return [
        _agent_to_response(agent, tools_by_agent.get(agent.id, []), mcp_by_agent.get(agent.id, []))
        for agent in agents
    ]


@router.post("/run")
async def run_agent(
    request: schemas.AgentRunRequest,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    if request.org_id != current_user.org_id:
        raise HTTPException(
            status_code=403,
            detail="Unauthorized. You do not have permission to run agents for this organization.",
        )

    stmt = select(models.AgentDefinition).where(
        (models.AgentDefinition.id == request.agent_id)
        & (models.AgentDefinition.org_id == current_user.org_id)
    )
    result = await db.execute(stmt)
    if not result.scalars().first():
        raise HTTPException(status_code=404, detail="Agent not found for this organization.")

    # Ensure persistent chat_sessions row exists immediately so History sidebar shows it even mid-run
    existing_session = await db.get(models.ChatSession, request.session_id)
    if not existing_session:
        title = (request.prompt or "New Session").strip().replace("\n", " ")[:48] or "New Session"
        db.add(
            models.ChatSession(
                id=request.session_id,
                org_id=current_user.org_id,
                agent_id=request.agent_id,
                user_uid=current_user.uid,
                title=title,
            )
        )
        await db.commit()
    elif existing_session.org_id != current_user.org_id:
        raise HTTPException(
            status_code=403,
            detail="Session belongs to another organization.",
        )
    elif existing_session.title in ("", "New Session"):
        existing_session.title = (request.prompt or "New Session").strip().replace("\n", " ")[:48] or "New Session"
        await db.commit()

    task = worker.execute_agent.delay(
        prompt=request.prompt,
        org_id=str(request.org_id),
        session_id=request.session_id,
        agent_id=str(request.agent_id),
    )

    ws_ticket = secrets.token_urlsafe(24)
    redis_client = aioredis.from_url(settings.normalized_redis_url)
    try:
        await redis_client.set(
            f"ws_ticket:{ws_ticket}",
            json.dumps({"task_id": task.id, "org_id": str(current_user.org_id)}),
            ex=WS_TICKET_TTL_SECONDS,
        )
        await redis_client.set(f"task_org:{task.id}", str(current_user.org_id), ex=3600)
    finally:
        await redis_client.aclose()

    return {
        "message": "Agent execution queued successfully",
        "task_id": task.id,
        "ws_ticket": ws_ticket,
    }


@router.post("/tool-approvals/{approval_id}")
async def respond_tool_approval(
    approval_id: str,
    decision: schemas.ToolApprovalDecision,
    current_user: models.User = Depends(require_organization),
):
    recorded = submit_approval_decision(
        approval_id,
        decision.approved,
        current_user.uid,
        str(current_user.org_id),
    )
    if not recorded:
        raise HTTPException(
            status_code=404,
            detail="Approval request not found, expired, or does not belong to your organization.",
        )
    return {
        "message": "Approval recorded",
        "approval_id": approval_id,
        "approved": decision.approved,
    }


@router.post("/tasks/{task_id}/cancel")
async def cancel_agent_task(
    task_id: str,
    current_user: models.User = Depends(require_organization),
):
    redis_client = aioredis.from_url(settings.normalized_redis_url)
    try:
        raw_owner = await redis_client.get(f"task_org:{task_id}")
        owner_org = raw_owner.decode("utf-8") if isinstance(raw_owner, bytes) else raw_owner
        if not owner_org or owner_org != str(current_user.org_id):
            raise HTTPException(
                status_code=404,
                detail="Task not found or does not belong to your organization.",
            )
        await redis_client.set(f"cancel_{task_id}", "1", ex=300)
        await redis_client.publish(
            f"channel_{task_id}",
            json.dumps({"status": "cancelled", "message": "Cancellation requested by user."}),
        )
    finally:
        await redis_client.aclose()
    return {"message": "Cancellation requested", "task_id": task_id, "status": "cancelled"}


@router.get("/{agent_id}/export")
async def export_agent_pack(
    agent_id: UUID,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.AgentDefinition).where(
        (models.AgentDefinition.id == agent_id)
        & (models.AgentDefinition.org_id == current_user.org_id)
    )
    agent = (await db.execute(stmt)).scalars().first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")

    tool_ids = await get_tool_ids_for_agent(db, agent.id)
    mcp_ids = await get_mcp_server_ids_for_agent(db, agent.id)

    tools_out = []
    if tool_ids:
        t_rows = (
            await db.execute(
                select(models.CustomTool).where(
                    models.CustomTool.id.in_(tool_ids),
                    models.CustomTool.org_id == current_user.org_id,
                )
            )
        ).scalars().all()
        tools_out = [
            {
                "name": t.name,
                "description": t.description,
                "python_code": t.python_code,
                "runtime": t.runtime,
                "requires_approval": bool(t.requires_approval),
            }
            for t in t_rows
        ]

    mcp_out = []
    if mcp_ids:
        m_rows = (
            await db.execute(
                select(models.McpServer).where(
                    models.McpServer.id.in_(mcp_ids),
                    models.McpServer.org_id == current_user.org_id,
                )
            )
        ).scalars().all()
        mcp_out = [
            {
                "name": m.name,
                "transport": m.transport,
                "endpoint_url": m.endpoint_url,
                "requires_approval": bool(m.requires_approval),
            }
            for m in m_rows
        ]

    skills = (
        await db.execute(
            select(models.AgentSkill).where(models.AgentSkill.org_id == current_user.org_id)
        )
    ).scalars().all()
    hooks = (
        await db.execute(
            select(models.AgentHook).where(models.AgentHook.org_id == current_user.org_id)
        )
    ).scalars().all()

    return {
        "schema_version": "mnemos-pack/v1",
        "agent": {
            "name": agent.name,
            "purpose": agent.purpose,
            "system_prompt": agent.system_prompt,
            "provider": agent.provider or "embedroute",
            "model_name": agent.model_name,
            "base_url": agent.base_url,
            "graph_json": agent.graph_json,
            "harness_config_json": agent.harness_config_json or "{}",
        },
        "tools": tools_out,
        "mcp_servers": mcp_out,
        "skills": [
            {
                "name": s.name,
                "description": s.description,
                "trigger_keywords": s.trigger_keywords,
                "instructions_md": s.instructions_md,
                "enabled": bool(s.enabled),
            }
            for s in skills
        ],
        "hooks": [
            {
                "name": h.name,
                "event": h.event,
                "hook_type": h.hook_type,
                "config_json": h.config_json,
                "priority": h.priority,
                "enabled": bool(h.enabled),
            }
            for h in hooks
        ],
    }


@router.post("/import", response_model=schemas.AgentDefinitionResponse)
async def import_agent_pack(
    pack: dict,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    agent_data = pack.get("agent")
    if not isinstance(agent_data, dict) or not str(agent_data.get("name") or "").strip():
        raise HTTPException(status_code=400, detail="Invalid mnemos-pack.json: missing agent.name.")

    new_agent = models.AgentDefinition(
        org_id=current_user.org_id,
        name=str(agent_data["name"]).strip(),
        purpose=str(agent_data.get("purpose") or "Imported agent").strip(),
        system_prompt=str(agent_data.get("system_prompt") or "You are a helpful assistant.").strip(),
        provider=str(agent_data.get("provider") or "embedroute").lower().strip(),
        model_name=str(agent_data.get("model_name") or "Qwen2.5-0.5B-Instruct").strip(),
        base_url=agent_data.get("base_url"),
        graph_json=agent_data.get("graph_json"),
        harness_config_json=str(agent_data.get("harness_config_json") or "{}"),
    )
    db.add(new_agent)
    await db.flush()

    created_tool_ids: list[UUID] = []
    for t in pack.get("tools") or []:
        if not isinstance(t, dict) or not t.get("name") or not t.get("python_code"):
            continue
        db_tool = models.CustomTool(
            org_id=current_user.org_id,
            name=str(t["name"]).strip(),
            description=str(t.get("description") or "Imported tool").strip(),
            python_code=str(t["python_code"]),
            runtime=str(t.get("runtime") or "cpu_sandbox"),
            risk_tier="unknown",
            sandbox_status="pending",
            requires_approval=bool(t.get("requires_approval", True)),
        )
        db.add(db_tool)
        await db.flush()
        created_tool_ids.append(db_tool.id)

    created_mcp_ids: list[UUID] = []
    for m in pack.get("mcp_servers") or []:
        if not isinstance(m, dict) or not m.get("name") or not m.get("endpoint_url"):
            continue
        existing_srv = (
            await db.execute(
                select(models.McpServer).where(
                    models.McpServer.org_id == current_user.org_id,
                    models.McpServer.endpoint_url == str(m["endpoint_url"]).strip(),
                )
            )
        ).scalars().first()
        if existing_srv:
            created_mcp_ids.append(existing_srv.id)
        else:
            db_srv = models.McpServer(
                org_id=current_user.org_id,
                name=str(m["name"]).strip(),
                transport=str(m.get("transport") or "http"),
                endpoint_url=str(m["endpoint_url"]).strip(),
                status="pending",
                requires_approval=bool(m.get("requires_approval", True)),
            )
            db.add(db_srv)
            await db.flush()
            created_mcp_ids.append(db_srv.id)

    if created_tool_ids:
        await sync_agent_tool_bindings(db, new_agent.id, current_user.org_id, created_tool_ids)
    if created_mcp_ids:
        await sync_agent_mcp_bindings(db, new_agent.id, current_user.org_id, created_mcp_ids)

    existing_skill_names = {
        r[0] for r in (
            await db.execute(
                select(models.AgentSkill.name).where(models.AgentSkill.org_id == current_user.org_id)
            )
        ).all()
    }
    for s in pack.get("skills") or []:
        if isinstance(s, dict) and s.get("name") and s.get("instructions_md"):
            sname = str(s["name"]).strip()
            if sname not in existing_skill_names:
                db.add(
                    models.AgentSkill(
                        org_id=current_user.org_id,
                        name=sname,
                        description=str(s.get("description") or ""),
                        trigger_keywords=str(s.get("trigger_keywords") or ""),
                        instructions_md=str(s["instructions_md"]),
                        enabled=bool(s.get("enabled", True)),
                    )
                )
                existing_skill_names.add(sname)

    existing_hook_names = {
        r[0] for r in (
            await db.execute(
                select(models.AgentHook.name).where(models.AgentHook.org_id == current_user.org_id)
            )
        ).all()
    }
    for h in pack.get("hooks") or []:
        if isinstance(h, dict) and h.get("name"):
            hname = str(h["name"]).strip()
            if hname not in existing_hook_names:
                db.add(
                    models.AgentHook(
                        org_id=current_user.org_id,
                        name=hname,
                        event=str(h.get("event") or "before_model"),
                        hook_type=str(h.get("hook_type") or "redact_pii"),
                        config_json=str(h.get("config_json") or "{}"),
                        priority=int(h.get("priority") or 100),
                        enabled=bool(h.get("enabled", True)),
                    )
                )
                existing_hook_names.add(hname)

    await db.commit()
    await db.refresh(new_agent)
    return _agent_to_response(new_agent, created_tool_ids, created_mcp_ids)


@router.websocket("/ws/{task_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    task_id: str,
    ticket: str | None = Query(default=None),
):
    if not ticket:
        await websocket.close(code=4401)
        return

    redis_client = aioredis.from_url(settings.normalized_redis_url)
    ticket_key = f"ws_ticket:{ticket}"
    raw_ticket = await redis_client.getdel(ticket_key)
    if not raw_ticket:
        await redis_client.aclose()
        await websocket.close(code=4401)
        return

    try:
        ticket_data = json.loads(raw_ticket.decode("utf-8") if isinstance(raw_ticket, bytes) else raw_ticket)
    except (json.JSONDecodeError, TypeError):
        await redis_client.aclose()
        await websocket.close(code=4401)
        return

    if ticket_data.get("task_id") != task_id:
        await redis_client.aclose()
        await websocket.close(code=4403)
        return

    await websocket.accept()
    pubsub = redis_client.pubsub()

    channel_name = f"channel_{task_id}"
    await pubsub.subscribe(channel_name)

    try:
        # Replay terminal event if the worker finished before this WebSocket subscribed
        cached_terminal = await redis_client.get(f"task_last_event:{task_id}")
        if cached_terminal:
            raw_text = cached_terminal.decode("utf-8") if isinstance(cached_terminal, bytes) else cached_terminal
            await websocket.send_text(raw_text)
            return

        async for message in pubsub.listen():
            if message["type"] == "message":
                data = message["data"].decode("utf-8")

                await websocket.send_text(data)

                payload = json.loads(data)
                if payload.get("status") in {"completed", "failed", "cancelled"}:
                    break

    except WebSocketDisconnect:
        pass
    finally:
        await pubsub.unsubscribe(channel_name)
        await redis_client.aclose()


@router.get("/{agent_id}", response_model=schemas.AgentDefinitionResponse)
async def get_agent_definition(
    agent_id: UUID,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.AgentDefinition).where(
        (models.AgentDefinition.id == agent_id)
        & (models.AgentDefinition.org_id == current_user.org_id)
    )
    result = await db.execute(stmt)
    agent = result.scalars().first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")
    tool_ids = await get_tool_ids_for_agent(db, agent.id)
    mcp_server_ids = await get_mcp_server_ids_for_agent(db, agent.id)
    return _agent_to_response(agent, tool_ids, mcp_server_ids)


@router.put("/{agent_id}", response_model=schemas.AgentDefinitionResponse)
async def update_agent_definition(
    agent_id: UUID,
    agent_data: schemas.AgentDefinitionCreate,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.AgentDefinition).where(
        (models.AgentDefinition.id == agent_id)
        & (models.AgentDefinition.org_id == current_user.org_id)
    )
    result = await db.execute(stmt)
    agent = result.scalars().first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")

    agent.name = agent_data.name.strip()
    agent.purpose = agent_data.purpose.strip()
    agent.system_prompt = agent_data.system_prompt.strip()
    agent.provider = (agent_data.provider or "embedroute").lower().strip()
    agent.model_name = agent_data.model_name.strip() or "Qwen2.5-0.5B-Instruct"
    agent.base_url = agent_data.base_url.strip() if agent_data.base_url else None
    if agent_data.graph_json is not None:
        agent.graph_json = agent_data.graph_json
    if agent_data.harness_config_json is not None:
        agent.harness_config_json = agent_data.harness_config_json

    await sync_agent_tool_bindings(
        db, agent.id, current_user.org_id, agent_data.tool_ids
    )
    await sync_agent_mcp_bindings(
        db, agent.id, current_user.org_id, agent_data.mcp_server_ids
    )

    await db.commit()
    await db.refresh(agent)
    tool_ids = await get_tool_ids_for_agent(db, agent.id)
    mcp_server_ids = await get_mcp_server_ids_for_agent(db, agent.id)
    return _agent_to_response(agent, tool_ids, mcp_server_ids)


@router.delete("/{agent_id}")
async def delete_agent_definition(
    agent_id: UUID,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.AgentDefinition).where(
        (models.AgentDefinition.id == agent_id)
        & (models.AgentDefinition.org_id == current_user.org_id)
    )
    result = await db.execute(stmt)
    agent = result.scalars().first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")

    await db.delete(agent)
    await db.commit()
    return {"message": "Agent deleted successfully."}
