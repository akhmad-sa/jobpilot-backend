from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import AuditLog, JobSource, User
from integrations.imap import ImapIngestionClient

router = APIRouter()


class ImapConnectRequest(BaseModel):
    source_name: str
    host: str
    port: int = 993
    username: EmailStr
    password: str


@router.post("/imap")
async def connect_imap_source(
    payload: ImapConnectRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # 1. Verifikasi bahwa pengguna telah menyetujui modal opt-in consent untuk akses inbox
    consent_res = await db.execute(
        select(AuditLog.id)
        .where(
            AuditLog.tenant_id == current_user.tenant_id,
            AuditLog.action == "INBOX_SYNC_CONSENT_GRANTED",
        )
        .limit(1)
    )
    if consent_res.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=403,
            detail="Persetujuan sinkronisasi kotak masuk (opt-in consent) belum diberikan.",
        )

    # 2. Uji koneksi ke server IMAP sebelum menyimpan kredensial
    client = ImapIngestionClient(
        host=payload.host,
        port=payload.port,
        username=payload.username,
        secret=payload.password,
    )
    if not client.test_connection():
        raise HTTPException(
            status_code=400,
            detail="Gagal terhubung ke server IMAP. Periksa host, port, atau App Password.",
        )

    # 3. Cegah duplikasi akun IMAP yang sama di dalam workspace pengguna ini
    existing_res = await db.execute(
        select(JobSource).where(
            JobSource.tenant_id == current_user.tenant_id,
            JobSource.source_type == "imap",
            JobSource.config["username"].astext == str(payload.username),
            JobSource.config["host"].astext == payload.host,
        )
    )
    existing = existing_res.scalar_one_or_none()

    if existing:
        old_cfg = dict(existing.config or {})
        old_cfg.update(
            {
                "provider": "imap",
                "host": payload.host,
                "port": payload.port,
                "username": str(payload.username),
                "password": payload.password,
            }
        )
        existing.source_name = payload.source_name
        existing.config = old_cfg
        existing.is_active = True
        await db.commit()
        await db.refresh(existing)
        return {
            "status": "connected",
            "source_id": str(existing.id),
            "source_name": existing.source_name,
        }

    # 4. Simpan sumber IMAP baru terisolasi pada tenant_id pemilik sesi
    source = JobSource(
        tenant_id=current_user.tenant_id,
        source_type="imap",
        source_name=payload.source_name,
        config={
            "provider": "imap",
            "host": payload.host,
            "port": payload.port,
            "username": str(payload.username),
            "password": payload.password,
            "watch_labels": ["INBOX"],
            "include_keywords": [],
            "exclude_keywords": [],
            "strict_label_only": False,
        },
        is_active=True,
    )
    db.add(source)
    await db.commit()
    await db.refresh(source)

    return {
        "status": "connected",
        "source_id": str(source.id),
        "source_name": source.source_name,
    }