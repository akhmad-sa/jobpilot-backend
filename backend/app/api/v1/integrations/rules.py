import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import JobSource
from integrations.gmail import GmailAuthService, GmailLabelService

router = APIRouter()

DEFAULT_INCLUDE_KEYWORDS = [
    "engineer", "developer", "architect", "manager", "analyst",
    "job", "hiring", "vacancy", "role", "lowongan", "karir", "career",
]
DEFAULT_EXCLUDE_KEYWORDS = [
    "unsubscribe", "receipt", "invoice", "password reset", "otp", "verification code",
]


class UpdateSourceRulesRequest(BaseModel):
    watch_labels: list[str] = []
    include_keywords: list[str] = []
    exclude_keywords: list[str] = []
    strict_label_only: bool = False


@router.get("/sources/{source_id}/available-labels")
async def get_available_labels(source_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(JobSource).where(JobSource.id == source_id))
    source = res.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="Sumber email tidak ditemukan")

    cfg = dict(source.config or {})
    if source.source_type != "gmail":
        return {"source_id": str(source.id), "available_labels": [], "selected_labels": cfg.get("watch_labels", [])}

    try:
        labels = await GmailLabelService.list_user_labels(cfg["access_token"])
    except Exception:
        if not cfg.get("refresh_token"):
            raise HTTPException(status_code=401, detail="Token Gmail kedaluwarsa, silakan hubungkan ulang Google")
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
async def get_source_rules(source_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(JobSource).where(JobSource.id == source_id))
    source = res.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="Sumber email tidak ditemukan")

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
    source_id: uuid.UUID,
    payload: UpdateSourceRulesRequest,
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(JobSource).where(JobSource.id == source_id))
    source = res.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="Sumber email tidak ditemukan")

    cfg = dict(source.config or {})
    cfg["watch_labels"] = [lbl.strip() for lbl in payload.watch_labels if lbl.strip()]
    cfg["include_keywords"] = [kw.strip().lower() for kw in payload.include_keywords if kw.strip()]
    cfg["exclude_keywords"] = [kw.strip().lower() for kw in payload.exclude_keywords if kw.strip()]
    cfg["strict_label_only"] = payload.strict_label_only
    source.config = cfg

    await db.commit()
    return {
        "status": "updated",
        "source_id": str(source.id),
        "rules": {
            "watch_labels": cfg["watch_labels"],
            "include_keywords": cfg["include_keywords"],
            "exclude_keywords": cfg["exclude_keywords"],
            "strict_label_only": cfg["strict_label_only"],
        },
    }