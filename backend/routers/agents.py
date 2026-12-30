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

    task = worker.execute_agent.delay(
        prompt=request.prompt,
        org_id=str(request.org_id),
        session_id=request.session_id,
        agent_id=str(request.agent_id),
    )

    ws_ticket = secrets.token_urlsafe(24)
    redis_client = aioredis.from_url(settings.redis_url)
    try:
        await redis_client.set(
            f"ws_ticket:{ws_ticket}",
            json.dumps({"task_id": task.id, "org_id": str(current_user.org_id)}),
            ex=WS_TICKET_TTL_SECONDS,
        )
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


@router.websocket("/ws/{task_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    task_id: str,
    ticket: str | None = Query(default=None),
):
    if not ticket:
        await websocket.close(code=4401)
        return

    redis_client = aioredis.from_url(settings.redis_url)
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
        async for message in pubsub.listen():
            if message["type"] == "message":
                data = message["data"].decode("utf-8")

                await websocket.send_text(data)

                payload = json.loads(data)
                if payload.get("status") in {"completed", "failed"}:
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
