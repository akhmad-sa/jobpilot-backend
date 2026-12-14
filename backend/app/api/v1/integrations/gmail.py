import secrets
import uuid
import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, get_password_hash
from app.models import JobSource, User
from integrations.gmail import GmailOAuthClient

router = APIRouter()
DEFAULT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@router.get("/gmail/callback")
async def gmail_oauth_callback(
    code: str | None = None,
    state: str = "login",
    error: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    if error or not code:
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/login?error={error or 'missing_code'}")

    token_data = await GmailOAuthClient.exchange_code(code)
    access_token = token_data.get("access_token")
    refresh_token = token_data.get("refresh_token")

    async with httpx.AsyncClient(timeout=15.0) as client:
        profile_res = await client.get(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        profile_res.raise_for_status()
        profile = profile_res.json()

    email = profile.get("email")
    full_name = profile.get("name") or email.split("@")[0]
    if not email:
        raise HTTPException(status_code=400, detail="Email tidak ditemukan dari akun Google")

    # Cari atau buat User pada Personal Workspace
    user_res = await db.execute(select(User).where(User.email == email))
    user = user_res.scalar_one_or_none()
    if not user:
        user = User(
            tenant_id=DEFAULT_TENANT_ID,
            email=email,
            hashed_password=get_password_hash(secrets.token_urlsafe(24)),
            full_name=full_name,
            role="owner",
        )
        db.add(user)
        await db.flush()

    # Simpan atau perbarui JobSource Gmail (otomatis terenkripsi via EncryptedJSON)
    src_res = await db.execute(
        select(JobSource).where(
            JobSource.tenant_id == user.tenant_id,
            JobSource.source_type == "gmail",
            JobSource.source_name == f"Gmail ({email})",
        )
    )
    job_source = src_res.scalar_one_or_none()

    if job_source:
        cfg = dict(job_source.config or {})
        cfg["access_token"] = access_token
        if refresh_token:
            cfg["refresh_token"] = refresh_token
        job_source.config = cfg
        job_source.is_active = True
    else:
        job_source = JobSource(
            tenant_id=user.tenant_id,
            source_type="gmail",
            source_name=f"Gmail ({email})",
            config={
                "email": email,
                "access_token": access_token,
                "refresh_token": refresh_token,
                "watch_labels": [],
                "include_keywords": [],
                "exclude_keywords": [],
                "strict_label_only": False,
            },
            is_active=True,
        )
        db.add(job_source)

    await db.commit()
    jwt_token = create_access_token(subject=user.id, tenant_id=str(user.tenant_id))
    return RedirectResponse(url=f"{settings.FRONTEND_URL}/auth/callback?token={jwt_token}")