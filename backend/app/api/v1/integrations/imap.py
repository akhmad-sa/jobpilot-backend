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
    # 1. Pastikan pengguna telah mencentang persetujuan pada modal opt-in
    req_audit = (
        await db.execute(
            select(AuditLog)
            .where(
                AuditLog.tenant_id == current_user.tenant_id,
                AuditLog.action.in_(
                    ["INBOX_SYNC_CONSENT_REQUESTED", "INBOX_SYNC_CONSENT_GRANTED"]
                ),
            )
            .order_by(AuditLog.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if not req_audit:
        raise HTTPException(
            status_code=403,
            detail="Persetujuan sinkronisasi kotak masuk (opt-in consent) belum diajukan.",
        )

    # 2. Verifikasi koneksi ke server IMAP terlebih dahulu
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

    # 3. Simpan atau perbarui JobSource IMAP pada tenant_id pengguna
    existing_res = await db.execute(
        select(JobSource).where(
            JobSource.tenant_id == current_user.tenant_id,
            JobSource.source_type == "imap",
            JobSource.config["username"].astext == str(payload.username),
            JobSource.config["host"].astext == payload.host,
        )
    )
    source = existing_res.scalar_one_or_none()

    if source:
        old_cfg = dict(source.config or {})
        old_cfg.update(
            {
                "provider": "imap",
                "host": payload.host,
                "port": payload.port,
                "username": str(payload.username),
                "password": payload.password,
            }
        )
        source.source_name = payload.source_name
        source.config = old_cfg
        source.is_active = True
    else:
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

    await db.flush()

    # 4. Catat INBOX_SYNC_CONSENT_GRANTED setelah verifikasi IMAP berhasil
    db.add(
        AuditLog(
            tenant_id=current_user.tenant_id,
            user_id=current_user.id,
            action="INBOX_SYNC_CONSENT_GRANTED",
            entity_type="job_source",
            entity_id=source.id,
            metadata_={
                "channel": "imap",
                "host": payload.host,
                "username": str(payload.username),
                "request_audit_id": str(req_audit.id),
                "consent_version": (req_audit.metadata_ or {}).get(
                    "consent_version", "v1.0-phase2"
                ),
            },
        )
    )

    await db.commit()
    await db.refresh(source)

    return {
        "status": "connected",
        "source_id": str(source.id),
        "source_name": source.source_name,
    }