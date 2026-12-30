import logging
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from firebase_admin import auth
from database import get_db
import models

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/users", tags=["Users"])
security = HTTPBearer()

@router.post("/sync")
async def sync_user_account(
    token: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db)
):
    try:
        decoded_token = auth.verify_id_token(token.credentials)
        uid = decoded_token.get("uid")
        email = decoded_token.get("email")
    except Exception as e:
        logger.warning("Firebase token verification failed: %s", type(e).__name__)
        raise HTTPException(
            status_code=401,
            detail=f"Invalid Firebase token: {str(e)}"
        )

    stmt = select(models.User).where(models.User.uid == uid)
    result = await db.execute(stmt)
    user = result.scalars().first()

    if user:
        return {
            "message": "User synchronized",
            "org_id": str(user.org_id) if user.org_id else None
        }

    # Re-link existing account when a verified Firebase identity matches the stored email
    if email and decoded_token.get("email_verified"):
        email_stmt = select(models.User).where(models.User.email == email)
        email_user = (await db.execute(email_stmt)).scalars().first()
        if email_user:
            email_user.uid = uid
            await db.commit()
            logger.info("Re-linked verified user email=%s to new Firebase uid", email)
            return {
                "message": "User synchronized",
                "org_id": str(email_user.org_id) if email_user.org_id else None
            }

    try:
        new_user = models.User(
            uid=uid,
            email=email,
            org_id=None
        )
        db.add(new_user)
        await db.commit()
        return {
            "message": "Account created",
            "org_id": None
        }
    except Exception:
        logger.exception("Failed to create user record during sync")
        await db.rollback()
        raise