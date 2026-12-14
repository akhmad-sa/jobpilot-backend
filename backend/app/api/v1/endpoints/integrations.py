import secrets
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, get_password_hash
from app.models.job_source import JobSource
from app.models.user import User
from integrations.gmail.client import GmailOAuthClient
from integrations.imap.client import ImapIngestionClient

router = APIRouter(prefix="/integrations", tags=["Integrations"])
DEFAULT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


class ImapConfigRequest(BaseModel):
    source_name: str
    host: str
    port: int = 993
    username: str
    password: str


@router.get("/gmail/callback")
async def gmail_oauth_callback(
    code: str | None = Query(default=None),
    state: str = Query(default="login:init"),
    error: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    if error or not code:
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/login?error={error or 'missing_code'}")

    mode = state.split(":")[0] if ":" in state else "login"

    # 1. Tukar authorization code dengan access & refresh token Google
    tokens = await GmailOAuthClient.exchange_code(code)
    access_token = tokens.get("access_token")
    refresh_token = tokens.get("refresh_token")

    # 2. Ambil profil email pengguna
    profile = await GmailOAuthClient.get_user_profile(access_token)
    email = profile.get("email")
    full_name = profile.get("name", email.split("@")[0])

    # 3. Cari atau buat User pada Personal Workspace
    user_res = await db.execute(select(User).where(User.email == email))
    user = user_res.scalar_one_or_none()
    if not user:
        user = User(
            tenant_id=DEFAULT_TENANT_ID,
            email=email,
            hashed_password=get_password_hash(secrets.token_urlsafe(32)),
            full_name=full_name,
            role="owner",
        )
        db.add(user)
        await db.flush()

    # 4. Simpan/Update JobSource (EncryptedJSON otomatis mengenkripsi token saat commit)
    src_res = await db.execute(
        select(JobSource).where(
            JobSource.tenant_id == user.tenant_id,
            JobSource.source_type == "gmail",
            JobSource.source_name == f"Gmail ({email})",
        )
    )
    source = src_res.scalar_one_or_none()

    token_payload = {"email": email, "access_token": access_token}
    if refresh_token:
        token_payload["refresh_token"] = refresh_token
    elif source and source.config.get("refresh_token"):
        token_payload["refresh_token"] = source.config["refresh_token"]

    if source:
        source.config = token_payload
        source.is_active = True
    else:
        source = JobSource(
            tenant_id=user.tenant_id,
            source_type="gmail",
            source_name=f"Gmail ({email})",
            config=token_payload,
            is_active=True,
        )
        db.add(source)

    await db.commit()

    if mode == "connect_source":
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/settings?gmail=connected")

    jwt_token = create_access_token(subject=user.id, tenant_id=str(user.tenant_id))
    return RedirectResponse(url=f"{settings.FRONTEND_URL}/auth/callback?token={jwt_token}")


@router.post("/imap")
async def register_imap_source(payload: ImapConfigRequest, db: AsyncSession = Depends(get_db)):
    client = ImapIngestionClient(
        host=payload.host,
        port=payload.port,
        username=payload.username,
        secret=payload.password,
    )
    try:
        client.test_connection()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Koneksi IMAP gagal: {exc}")

    source = JobSource(
        tenant_id=DEFAULT_TENANT_ID,
        source_type="imap",
        source_name=payload.source_name,
        config={
            "host": payload.host,
            "port": payload.port,
            "username": payload.username,
            "password": payload.password,
        },
        is_active=True,
    )
    db.add(source)
    await db.commit()
    return {"status": "connected", "source_id": str(source.id), "source_name": source.source_name}


@router.get("/sources")
async def list_sources(db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(JobSource).where(JobSource.tenant_id == DEFAULT_TENANT_ID))
    sources = res.scalars().all()
    return [
        {
            "id": str(s.id),
            "source_type": s.source_type,
            "source_name": s.source_name,
            "is_active": s.is_active,
            "last_synced_at": s.last_synced_at,
            "account": s.config.get("email") or s.config.get("username"),
        }
        for s in sources
    ]


@router.post("/sources/{source_id}/test-sync")
async def test_sync_source(source_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(JobSource).where(JobSource.id == source_id))
    source = res.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="Sumber tidak ditemukan")

    emails = []
    if source.source_type == "gmail":
        cfg = dict(source.config)
        try:
            emails = await GmailOAuthClient.fetch_job_emails(cfg["access_token"], max_results=5)
        except Exception:
            if not cfg.get("refresh_token"):
                raise HTTPException(status_code=401, detail="Refresh token tidak tersedia, silakan hubungkan ulang Gmail")
            refreshed = await GmailOAuthClient.refresh_access_token(cfg["refresh_token"])
            cfg["access_token"] = refreshed["access_token"]
            source.config = cfg
            emails = await GmailOAuthClient.fetch_job_emails(cfg["access_token"], max_results=5)

    elif source.source_type == "imap":
        cfg = source.config
        client = ImapIngestionClient(
            host=cfg["host"],
            port=cfg.get("port", 993),
            username=cfg["username"],
            secret=cfg["password"],
        )
        emails = client.fetch_unread_messages(limit=5)

    source.last_synced_at = datetime.now(timezone.utc)
    await db.commit()
    return {
        "source_name": source.source_name,
        "fetched_count": len(emails),
        "preview": [{"subject": e["subject"], "sender": e["sender"]} for e in emails],
    }