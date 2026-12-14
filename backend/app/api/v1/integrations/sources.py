import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import JobSource
from integrations.gmail import GmailAuthService, GmailFetcherService
from integrations.imap import ImapIngestionClient

router = APIRouter()


@router.get("/sources")
async def list_sources(db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(JobSource).order_by(JobSource.created_at.desc()))
    sources = res.scalars().all()
    return [
        {
            "id": str(s.id),
            "source_type": s.source_type,
            "source_name": s.source_name,
            "is_active": s.is_active,
            "last_synced_at": s.last_synced_at,
            "watch_labels": (s.config or {}).get("watch_labels", []),
            "strict_label_only": (s.config or {}).get("strict_label_only", False),
        }
        for s in sources
    ]


@router.post("/sources/{source_id}/test-sync")
async def test_sync_source(source_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(JobSource).where(JobSource.id == source_id))
    source = res.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="Sumber email tidak ditemukan")

    cfg = dict(source.config or {})
    if source.source_type == "gmail":
        try:
            messages = await GmailFetcherService.fetch_messages(
                access_token=cfg["access_token"],
                watch_labels=cfg.get("watch_labels"),
                include_keywords=cfg.get("include_keywords"),
                max_results=5,
            )
        except Exception:
            if not cfg.get("refresh_token"):
                raise HTTPException(status_code=401, detail="Token Gmail kedaluwarsa, silakan login ulang")
            refreshed = await GmailAuthService.refresh_token(cfg["refresh_token"])
            cfg["access_token"] = refreshed["access_token"]
            source.config = cfg
            await db.commit()
            messages = await GmailFetcherService.fetch_messages(
                access_token=cfg["access_token"],
                watch_labels=cfg.get("watch_labels"),
                include_keywords=cfg.get("include_keywords"),
                max_results=5,
            )
    elif source.source_type == "imap":
        client = ImapIngestionClient(
            host=cfg["host"],
            port=cfg.get("port", 993),
            username=cfg["username"],
            secret=cfg["password"],
        )
        messages = client.fetch_unread_messages(limit=5)
    else:
        messages = []

    return {
        "source_id": str(source.id),
        "fetched_count": len(messages),
        "samples": [
            {
                "subject": m.get("subject"),
                "sender": m.get("sender"),
                "matched_labels": m.get("matched_labels", []),
            }
            for m in messages
        ],
    }