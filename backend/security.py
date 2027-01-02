from pathlib import Path
import json
import os
import firebase_admin
from firebase_admin import credentials, auth
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from config import settings
from database import get_db
import models

LOCAL_DEV_UID = "local-dev-owner"

_firebase_ready = False
_firebase_project_id: str | None = None
if not settings.local_dev_auth and not firebase_admin._apps:
    cred_json_env = (
        settings.firebase_credentials_json
        or os.getenv("FIREBASE_CREDENTIALS_JSON")
        or os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")
    )
    cred_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS") or str(
        Path(__file__).resolve().parent / "firebase-adminsdk.json"
    )
    if cred_json_env:
        parsed_cred = json.loads(cred_json_env)
        _firebase_project_id = parsed_cred.get("project_id")
        cred = credentials.Certificate(parsed_cred)
        firebase_admin.initialize_app(cred)
        _firebase_ready = True
    elif Path(cred_path).is_file():
        cred = credentials.Certificate(cred_path)
        _firebase_project_id = getattr(cred, "project_id", None)
        firebase_admin.initialize_app(cred)
        _firebase_ready = True
elif firebase_admin._apps:
    _firebase_ready = True
    _firebase_project_id = getattr(firebase_admin.get_app(), "project_id", None)

security = HTTPBearer(auto_error=False)


async def _get_or_create_local_dev_user(db: AsyncSession) -> models.User:
    stmt = select(models.User).where(models.User.uid == LOCAL_DEV_UID)
    user = (await db.execute(stmt)).scalars().first()
    if user and user.org_id:
        return user

    org_stmt = select(models.Organization).where(
        models.Organization.name == settings.local_dev_org_name
    )
    org = (await db.execute(org_stmt)).scalars().first()
    if not org:
        org = models.Organization(name=settings.local_dev_org_name)
        db.add(org)
        await db.flush()

    if not user:
        user = models.User(
            uid=LOCAL_DEV_UID,
            email=settings.local_dev_email,
            org_id=org.id,
            role="owner",
        )
        db.add(user)
    else:
        user.org_id = org.id
        user.role = "owner"

    await db.commit()
    await db.refresh(user)
    return user


async def get_current_user(
    token: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_db)
):
    """Gatekeeper 1: Verifies Identity (Who are you?)"""
    if settings.local_dev_auth and (not token or token.credentials in ("", "local-dev")):
        return await _get_or_create_local_dev_user(db)

    if not token or not token.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if settings.local_dev_auth and not _firebase_ready:
        return await _get_or_create_local_dev_user(db)

    try:
        decoded_token = auth.verify_id_token(token.credentials)
        uid = decoded_token.get("uid")

        if not uid:
            raise ValueError("Invalid token payload")

    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    stmt = select(models.User).where(models.User.uid == uid)
    result = await db.execute(stmt)
    user = result.scalars().first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User not registered in Mnemos"
        )

    return user


async def require_organization(current_user: models.User = Depends(get_current_user)):
    """Gatekeeper 2: Verifies Workspace (Do you have a desk here?)"""
    if not current_user.org_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must create or join a workspace to perform this action."
        )
    return current_user


def require_role(*allowed_roles: str):
    """Gatekeeper 3: Verifies RBAC role within the organization."""
    allowed = {r.lower() for r in allowed_roles}

    async def _checker(current_user: models.User = Depends(require_organization)):
        user_role = (current_user.role or "member").lower()
        if user_role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient role '{user_role}'. Required: {sorted(allowed)}.",
            )
        return current_user

    return _checker