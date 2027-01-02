import secrets
import uuid
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from database import get_db
import models
import schemas
from security import get_current_user, require_organization
from audit import record_audit_event

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.get("", response_model=list[schemas.OrganizationResponse])
async def get_organizations(
    current_user: models.User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if not current_user.org_id:
        return []

    stmt = select(models.Organization).where(models.Organization.id == current_user.org_id)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("")
async def create_organization(
    org_data: schemas.OrganizationCreate,
    current_user: models.User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.org_id:
        raise HTTPException(status_code=403, detail="Account is already permanently linked to an organization.")

    new_org = models.Organization(
        id=uuid.uuid4(),
        name=org_data.name,
        invite_code=secrets.token_urlsafe(12),
    )
    db.add(new_org)
    await db.flush()

    current_user.org_id = new_org.id
    current_user.role = "owner"
    db.add(current_user)
    await record_audit_event(
        db,
        org_id=new_org.id,
        user_uid=current_user.uid,
        action="organization.created",
        target_type="organization",
        target_id=str(new_org.id),
        metadata={"name": new_org.name},
    )

    await db.commit()
    return {
        "id": str(new_org.id),
        "name": new_org.name,
        "org_id": str(new_org.id),
        "invite_code": new_org.invite_code,
        "message": "Workspace created successfully.",
    }


@router.post("/{org_id}/invite-code/rotate")
async def rotate_invite_code(
    org_id: UUID,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db),
):
    if current_user.org_id != org_id:
        raise HTTPException(status_code=403, detail="Unauthorized. You do not belong to this organization.")

    stmt = select(models.Organization).where(models.Organization.id == org_id)
    result = await db.execute(stmt)
    org = result.scalars().first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found.")

    org.invite_code = secrets.token_urlsafe(12)
    await db.commit()
    return {"org_id": str(org.id), "invite_code": org.invite_code}


@router.post("/{org_id}/join")
async def join_organization(
    org_id: UUID,
    payload: schemas.OrganizationJoinRequest,
    current_user: models.User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if current_user.org_id:
        raise HTTPException(status_code=403, detail="Account is already permanently linked to an organization.")

    stmt = select(models.Organization).where(models.Organization.id == org_id)
    result = await db.execute(stmt)
    org = result.scalars().first()

    if not org:
        raise HTTPException(status_code=404, detail="Organization not found. Check the ID.")

    provided = (payload.invite_code or "").strip()
    if not org.invite_code or not secrets.compare_digest(org.invite_code, provided):
        raise HTTPException(status_code=403, detail="Invalid organization invite code.")

    current_user.org_id = org.id
    current_user.role = "member"
    db.add(current_user)
    await record_audit_event(
        db,
        org_id=org.id,
        user_uid=current_user.uid,
        action="organization.joined",
        target_type="organization",
        target_id=str(org.id),
    )
    await db.commit()

    return {"message": f"Successfully joined {org.name}", "org_id": str(org.id)}
