import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from database import get_db
import models
import schemas
from security import require_organization
from agent_tool_bindings import get_bound_agents_for_tool, ensure_tool_is_unbound
from tool_sandbox import validate_tool_for_save

router = APIRouter(prefix="/tools", tags=["Custom Tools"])


def _tool_requires_approval(tool: models.CustomTool) -> bool:
    return bool(tool.requires_approval)


def _tool_to_response(tool: models.CustomTool, bound_agents: list[models.AgentDefinition]) -> schemas.CustomToolResponse:
    return schemas.CustomToolResponse(
        id=tool.id,
        name=tool.name,
        description=tool.description,
        python_code=tool.python_code,
        risk_tier=tool.risk_tier or "unknown",
        sandbox_status=tool.sandbox_status or "pending",
        requires_approval=_tool_requires_approval(tool),
        runtime=tool.runtime or "cpu_sandbox",
        sandbox_report=tool.sandbox_report,
        bound_agents=[
            schemas.BoundAgentSummary(id=a.id, name=a.name) for a in bound_agents
        ],
    )


def _apply_sandbox_metadata(tool: models.CustomTool, report) -> None:
    tool.risk_tier = report.risk_tier
    tool.sandbox_status = "passed" if report.passed else "failed"
    tool.sandbox_report = json.dumps(report.to_dict())
    tool.requires_approval = bool(report.requires_approval)


@router.post("/sandbox-test", response_model=schemas.ToolSandboxTestResponse)
async def sandbox_test_tool(
    payload: schemas.ToolSandboxTestRequest,
    current_user: models.User = Depends(require_organization),
):
    report = validate_tool_for_save(
        payload.python_code,
        payload.description,
        payload.test_input,
    )
    return schemas.ToolSandboxTestResponse(
        passed=report.passed,
        risk_tier=report.risk_tier,
        requires_approval=report.requires_approval,
        issues=report.issues,
        test_output=report.test_output,
        test_error=report.test_error,
        hints=report.hints,
    )


@router.post("", response_model=schemas.CustomToolResponse)
async def create_custom_tool(
    tool: schemas.CustomToolCreate,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    report = validate_tool_for_save(tool.python_code, tool.description, tool.test_input)
    if not report.passed:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Tool failed sandbox validation. Fix issues and run sandbox test.",
                "sandbox": report.to_dict(),
            },
        )

    runtime = (tool.runtime or "cpu_sandbox").lower().strip()
    if runtime not in {"cpu_sandbox", "gpu_worker"}:
        raise HTTPException(status_code=400, detail="runtime must be 'cpu_sandbox' or 'gpu_worker'.")

    db_tool = models.CustomTool(
        org_id=current_user.org_id,
        name=tool.name.replace(" ", "_").lower(),
        description=tool.description,
        python_code=tool.python_code,
        runtime=runtime,
    )
    _apply_sandbox_metadata(db_tool, report)
    db.add(db_tool)
    await db.commit()
    await db.refresh(db_tool)
    return _tool_to_response(db_tool, [])


@router.get("", response_model=list[schemas.CustomToolResponse])
async def list_custom_tools(
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.CustomTool).where(models.CustomTool.org_id == current_user.org_id)
    result = await db.execute(stmt)
    tools = result.scalars().all()
    if not tools:
        return []

    tool_ids = [t.id for t in tools]
    bound_stmt = (
        select(models.AgentToolBinding.tool_id, models.AgentDefinition)
        .join(
            models.AgentDefinition,
            models.AgentDefinition.id == models.AgentToolBinding.agent_id,
        )
        .where(
            models.AgentToolBinding.tool_id.in_(tool_ids),
            models.AgentDefinition.org_id == current_user.org_id,
        )
    )
    bound_result = await db.execute(bound_stmt)
    agents_by_tool: dict[UUID, list[models.AgentDefinition]] = {tid: [] for tid in tool_ids}
    for tid, agent in bound_result.all():
        agents_by_tool[tid].append(agent)

    return [_tool_to_response(tool, agents_by_tool.get(tool.id, [])) for tool in tools]


@router.put("/{tool_id}", response_model=schemas.CustomToolResponse)
async def update_custom_tool(
    tool_id: UUID,
    tool_data: schemas.CustomToolCreate,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.CustomTool).where(
        (models.CustomTool.id == tool_id) & (models.CustomTool.org_id == current_user.org_id)
    )
    result = await db.execute(stmt)
    tool = result.scalars().first()

    if not tool:
        raise HTTPException(status_code=404, detail="Custom tool not found.")

    await ensure_tool_is_unbound(db, tool.id, current_user.org_id, action="update")

    report = validate_tool_for_save(tool_data.python_code, tool_data.description, tool_data.test_input)
    if not report.passed:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Tool failed sandbox validation. Fix issues and run sandbox test.",
                "sandbox": report.to_dict(),
            },
        )

    runtime = (tool_data.runtime or "cpu_sandbox").lower().strip()
    if runtime not in {"cpu_sandbox", "gpu_worker"}:
        raise HTTPException(status_code=400, detail="runtime must be 'cpu_sandbox' or 'gpu_worker'.")

    tool.name = tool_data.name.replace(" ", "_").lower()
    tool.description = tool_data.description
    tool.python_code = tool_data.python_code
    tool.runtime = runtime
    _apply_sandbox_metadata(tool, report)

    await db.commit()
    await db.refresh(tool)
    bound = await get_bound_agents_for_tool(db, tool.id, current_user.org_id)
    return _tool_to_response(tool, bound)


@router.delete("/{tool_id}")
async def delete_custom_tool(
    tool_id: UUID,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(models.CustomTool).where(
        (models.CustomTool.id == tool_id) & (models.CustomTool.org_id == current_user.org_id)
    )
    result = await db.execute(stmt)
    tool = result.scalars().first()

    if not tool:
        raise HTTPException(status_code=404, detail="Custom tool not found.")

    await ensure_tool_is_unbound(db, tool.id, current_user.org_id, action="delete")

    await db.delete(tool)
    await db.commit()

    return {"message": "Custom tool deleted successfully."}
