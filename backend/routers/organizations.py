import secrets
import uuid
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError
from sqlalchemy.future import select
from database import get_db
import models
import schemas
from security import get_current_user, require_organization
from auth_utils import encrypt_api_key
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


@router.post("/{org_id}/secrets")
async def add_secret(
    org_id: UUID,
    secret_data: schemas.SecretCreate,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db)
):
    if current_user.org_id != org_id:
        raise HTTPException(status_code=403, detail="Unauthorized. You do not belong to this organization.")

    encrypted_val = encrypt_api_key(secret_data.raw_api_key)
    preview = f"{secret_data.raw_api_key[:4]}...{secret_data.raw_api_key[-4:]}" if len(secret_data.raw_api_key) > 8 else "****"

    new_secret = models.OrganizationSecret(
        org_id=current_user.org_id,
        provider=secret_data.provider,
        encrypted_key=encrypted_val,
        key_preview=preview,
    )

    db.add(new_secret)
    await record_audit_event(
        db,
        org_id=current_user.org_id,
        user_uid=current_user.uid,
        action="secret.created",
        target_type="secret",
        metadata={"provider": secret_data.provider, "key_preview": preview},
    )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"An API key for provider '{secret_data.provider}' already exists. Update or delete it first.",
        )

    return {"message": "Key securely stored.", "key_preview": preview}


@router.get("/{org_id}/secrets", response_model=list[schemas.SecretResponse])
async def get_secrets(
    org_id: UUID,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db)
):
    if current_user.org_id != org_id:
        raise HTTPException(status_code=403, detail="Unauthorized. You do not belong to this organization.")

    stmt = select(models.OrganizationSecret).where(models.OrganizationSecret.org_id == org_id)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.put("/{org_id}/secrets/{secret_id}")
async def update_secret(
    org_id: UUID,
    secret_id: UUID,
    secret_data: schemas.SecretUpdate,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db)
):
    if current_user.org_id != org_id:
        raise HTTPException(status_code=403, detail="Unauthorized. You do not belong to this organization.")

    stmt = select(models.OrganizationSecret).where(
        (models.OrganizationSecret.org_id == org_id) & (models.OrganizationSecret.id == secret_id)
    )
    result = await db.execute(stmt)
    secret = result.scalars().first()

    if not secret:
        raise HTTPException(status_code=404, detail="Secret not found.")

    if secret_data.provider:
        secret.provider = secret_data.provider
    if secret_data.raw_api_key:
        secret.encrypted_key = encrypt_api_key(secret_data.raw_api_key)
        secret.key_preview = f"{secret_data.raw_api_key[:4]}...{secret_data.raw_api_key[-4:]}" if len(secret_data.raw_api_key) > 8 else "****"

    await db.commit()
    await db.refresh(secret)
    return {"message": "Secret updated successfully.", "key_preview": secret.key_preview}


@router.delete("/{org_id}/secrets/{secret_id}")
async def delete_secret(
    org_id: UUID,
    secret_id: UUID,
    current_user: models.User = Depends(require_organization),
    db: AsyncSession = Depends(get_db)
):
    if current_user.org_id != org_id:
        raise HTTPException(status_code=403, detail="Unauthorized. You do not belong to this organization.")

    stmt = select(models.OrganizationSecret).where(
        (models.OrganizationSecret.org_id == org_id) & (models.OrganizationSecret.id == secret_id)
    )
    result = await db.execute(stmt)
    secret = result.scalars().first()

    if not secret:
        raise HTTPException(status_code=404, detail="Secret not found.")

    await db.delete(secret)
    await db.commit()

    return {"message": "Secret deleted successfully."}