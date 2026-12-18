import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import AuditLog, JobSource, User, UserSourceSubscription
from integrations.gmail import GmailAuthService, GmailLabelService

router = APIRouter()
SHARED_CATALOG_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")

DEFAULT_INCLUDE_KEYWORDS = [    
    "job", "hiring", "vacancy", "role", "lowongan", "karir", "career",
]
DEFAULT_EXCLUDE_KEYWORDS = [
    "unsubscribe", "receipt", "invoice", "password reset", "otp", "verification code", "thank you for applying", "update on your application",
    "application received", "application status", "interview schedule", "interview invitation", "interview confirmation", "interview feedback",
    "hired near you", "open to work"
]


class UpdateSourceRulesRequest(BaseModel):
    watch_labels: list[str] = []
    include_keywords: list[str] = []
    exclude_keywords: list[str] = []
    strict_label_only: bool = False
    location: str | None = None
    locations: list[str] | None = None  # disiapkan untuk multi-lokasi & kota


async def _get_authorized_source(
    source_id: uuid.UUID,
    current_user: User,
    db: AsyncSession,
) -> JobSource:
    res = await db.execute(select(JobSource).where(JobSource.id == source_id))
    source = res.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="Sumber tidak ditemukan")

    # Isolasi ketat khusus untuk sumber kotak masuk (gmail & imap)
    if source.source_type in {"gmail", "imap"}:
        if source.tenant_id != current_user.tenant_id:
            raise HTTPException(
                status_code=403,
                detail="Anda tidak memiliki akses ke sumber kotak masuk ini.",
            )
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

    return source


@router.get("/sources/{source_id}/available-labels")
async def get_available_labels(
    source_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    source = await _get_authorized_source(source_id, current_user, db)

    cfg = dict(source.config or {})
    if source.source_type != "gmail":
        return {
            "source_id": str(source.id),
            "available_labels": [],
            "selected_labels": cfg.get("watch_labels", []),
        }

    try:
        labels = await GmailLabelService.list_user_labels(cfg["access_token"])
    except Exception:
        if not cfg.get("refresh_token"):
            raise HTTPException(
                status_code=401,
                detail="Token Gmail kedaluwarsa, silakan hubungkan ulang Google",
            )
        refreshed = await GmailAuthService.refresh_token(cfg["refresh_token"])
        cfg["access_token"] = refreshed["access_token"]
        source.config = cfg
        await db.commit()
        labels = await GmailLabelService.list_user_labels(cfg["access_token"])

    return {
        "source_id": str(source.id),
        "available_labels": labels,
        "selected_labels": cfg.get("watch_labels", []),
    }


@router.get("/sources/{source_id}/rules")
async def get_source_rules(
    source_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    source = await _get_authorized_source(source_id, current_user, db)

    cfg = source.config or {}
    return {
        "source_id": str(source.id),
        "watch_labels": cfg.get("watch_labels", []),
        "include_keywords": cfg.get("include_keywords") or DEFAULT_INCLUDE_KEYWORDS,
        "exclude_keywords": cfg.get("exclude_keywords") or DEFAULT_EXCLUDE_KEYWORDS,
        "strict_label_only": cfg.get("strict_label_only", False),
    }


@router.put("/sources/{source_id}/rules")
async def update_source_rules(
    source_id: str,
    payload: UpdateSourceRulesRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(JobSource).where(
            JobSource.id == source_id,
            JobSource.tenant_id.in_([current_user.tenant_id, SHARED_CATALOG_TENANT_ID]),
        )
    )
    source = res.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="Sumber tidak ditemukan.")

    cfg = dict(source.config or {})
    cfg["watch_labels"] = [l.strip() for l in payload.watch_labels if l.strip()]
    cfg["include_keywords"] = [k.strip() for k in payload.include_keywords if k.strip()]
    cfg["exclude_keywords"] = [k.strip() for k in payload.exclude_keywords if k.strip()]

    if payload.location is not None:
        cfg["location"] = payload.location.strip()
        # Reset cooldown LinkedIn jika lokasi diubah agar bisa ditarik ulang?
        # (Opsional — saat ini dibiarkan agar limiter 6 jam tetap aktif)

    if payload.locations is not None:
        clean_locs = [l.strip() for l in payload.locations if l.strip()]
        cfg["locations"] = clean_locs
        cfg["location"] = clean_locs[0] if clean_locs else ""

    source.config = cfg
    flag_modified(source, "config")

    await db.commit()
    return {
        "status": "updated",
        "source_id": str(source.id),
        "rules": {
            "watch_labels": cfg.get("watch_labels", []),
            "include_keywords": cfg["include_keywords"],
            "exclude_keywords": cfg["exclude_keywords"],
            "strict_label_only": cfg.get("strict_label_only", False),
            "location": cfg.get("location", ""),
            "locations": cfg.get("locations", []),
        },
    }

@router.delete("/sources/{source_id}")
async def delete_source(
    source_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(JobSource).where(
            JobSource.id == source_id,
            JobSource.tenant_id.in_([current_user.tenant_id, SHARED_CATALOG_TENANT_ID]),
        )
    )
    source = res.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="Sumber tidak ditemukan.")

    # Sumber global: hanya nonaktifkan langganan user ini
    if str(source.tenant_id) == SHARED_CATALOG_TENANT_ID:
        sub_res = await db.execute(
            select(UserSourceSubscription).where(
                UserSourceSubscription.tenant_id == current_user.tenant_id,
                UserSourceSubscription.source_id == source.id,
            )
        )
        sub = sub_res.scalar_one_or_none()
        if not sub:
            raise HTTPException(status_code=404, detail="Langganan sumber tidak ditemukan.")

        sub.is_active = False
        await db.commit()
        return {"status": "unsubscribed", "source_id": source_id}

    # Sumber privat (Gmail / IMAP): hapus permanen
    await db.delete(source)
    await db.commit()
    return {"status": "deleted", "source_id": source_id}