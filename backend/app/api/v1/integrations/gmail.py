import secrets
import traceback
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, get_password_hash as hash_password
from app.models import JobSource, Tenant, User
from integrations.gmail import GmailAuthService

router = APIRouter()


@router.get("/gmail/callback")
async def gmail_oauth_callback(
    code: str | None = Query(default=None),
    state: str = Query(default="login"),
    error: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    if error or not code:
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/login?error={error or 'missing_oauth_code'}"
        )

    # Format state: "login:<nonce>" atau "connect:<tenant_id>:<user_id>:<nonce>"
    parts = state.split(":")
    mode = parts[0]

    try:
        token_data = await GmailAuthService.exchange_code_for_tokens(code)
        access_token = token_data["access_token"]
        user_info = await GmailAuthService.get_user_info(access_token)
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"OAuth Google gagal ({settings.GMAIL_REDIRECT_URI}): {exc}",
        )

    email = user_info.get("email")
    if not email:
        raise HTTPException(status_code=400, detail="Email tidak ditemukan dari Google.")

    try:
        # 1. Jalur Opt-In Connect Inbox (mengikat JobSource ke tenant_id pemohon)
        if mode == "connect":
            if len(parts) < 3:
                raise HTTPException(
                    status_code=400,
                    detail="State OAuth tidak memuat identitas workspace pengguna.",
                )
            target_tenant_id = uuid.UUID(parts[1])

            src_res = await db.execute(
                select(JobSource).where(
                    JobSource.tenant_id == target_tenant_id,
                    JobSource.source_type == "gmail",
                    JobSource.source_name == f"Gmail ({email})",
                )
            )
            source = src_res.scalar_one_or_none()
            old_cfg = dict(source.config or {}) if source else {}

            cfg = {
                "provider": "gmail",
                "email": email,
                "access_token": access_token,
                "refresh_token": token_data.get("refresh_token") or old_cfg.get("refresh_token"),
                "watch_labels": old_cfg.get("watch_labels", []),
                "strict_label_only": old_cfg.get("strict_label_only", False),
            }
            if source:
                source.config = cfg
                source.is_active = True
            else:
                db.add(
                    JobSource(
                        tenant_id=target_tenant_id,
                        source_type="gmail",
                        source_name=f"Gmail ({email})",
                        config=cfg,
                        is_active=True,
                    )
                )
            await db.commit()
            return RedirectResponse(url=f"{settings.FRONTEND_URL}/?inbox_connected=1")

        # 2. Jalur Login Dasar (setiap pengguna baru mendapat Tenant workspace sendiri)
        user_res = await db.execute(select(User).where(User.email == email))
        user = user_res.scalar_one_or_none()
        if not user:
            full_name = user_info.get("name") or email.split("@")[0]
            tenant = Tenant(
                name=f"{full_name} Workspace",
                plan="personal",
            )
            db.add(tenant)
            await db.flush()

            user = User(
                tenant_id=tenant.id,
                email=email,
                hashed_password=hash_password(secrets.token_urlsafe(24)),
                full_name=full_name,
                role="owner",
                is_active=True,
            )
            db.add(user)
            await db.commit()
            await db.refresh(user)

        jwt_token = create_access_token(str(user.id), str(user.tenant_id))
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/auth/callback?token={jwt_token}")

    except HTTPException:
        raise
    except Exception as exc:
        await db.rollback()
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Callback DB/JWT error ({type(exc).__name__}): {exc}",
        )