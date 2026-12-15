import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import JobSource
from integrations.directories import ArbeitnowAdapter, RssJobBoardAdapter
from integrations.gmail import GmailAuthService, GmailFetcherService
from integrations.imap import ImapIngestionClient

router = APIRouter()


def _serialize_source(s: JobSource) -> dict:
    cfg = s.config or {}
    base = {
        "id": str(s.id),
        "source_type": s.source_type,
        "provider": cfg.get("provider") or s.source_type,
        "source_name": s.source_name,
        "is_active": s.is_active,
        "last_synced_at": s.last_synced_at,
        "include_keywords": cfg.get("include_keywords", []),
        "exclude_keywords": cfg.get("exclude_keywords", []),
    }

    if s.source_type in {"gmail", "imap"}:
        base["watch_labels"] = cfg.get("watch_labels", [])
        base["strict_label_only"] = cfg.get("strict_label_only", False)
    elif s.source_type in {"directory", "rss"}:
        base["feed_url"] = cfg.get("feed_url")
        base["country_code"] = cfg.get("country_code")
        base["remote_only"] = cfg.get("remote_only", False)

    return base


@router.get("/sources")
async def list_sources(
    source_type: str | None = Query(
        default=None,
        description="Filter berdasarkan tipe sumber: gmail, imap, directory, atau rss",
    ),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(JobSource).order_by(JobSource.created_at.desc())
    if source_type:
        stmt = stmt.where(JobSource.source_type == source_type.strip().lower())

    res = await db.execute(stmt)
    sources = res.scalars().all()
    return [_serialize_source(s) for s in sources]


@router.post("/sources/{source_id}/test-sync")
async def test_sync_source(source_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(JobSource).where(JobSource.id == source_id))
    source = res.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="Sumber tidak ditemukan")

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
        samples = [
            {"subject": m.get("subject"), "sender": m.get("sender"), "matched_labels": m.get("matched_labels", [])}
            for m in messages
        ]
    elif source.source_type == "imap":
        client = ImapIngestionClient(
            host=cfg["host"],
            port=cfg.get("port", 993),
            username=cfg["username"],
            secret=cfg["password"],
        )
        messages = client.fetch_unread_messages(limit=5)
        samples = [{"subject": m.get("subject"), "sender": m.get("sender")} for m in messages]
    elif source.source_type == "directory" and cfg.get("provider") == "arbeitnow":
        items = await ArbeitnowAdapter.fetch_jobs(
            api_url=cfg.get("feed_url"),
            include_keywords=cfg.get("include_keywords"),
            exclude_keywords=cfg.get("exclude_keywords"),
            remote_only=cfg.get("remote_only", False),
            limit=5,
        )
        samples = [{"title": i["title"], "company": i["company"], "location": i["location"]} for i in items]
    elif source.source_type == "rss" and cfg.get("feed_url"):
        items = await RssJobBoardAdapter.fetch_feed(
            feed_url=cfg["feed_url"],
            provider_name=cfg.get("provider", "rss"),
            include_keywords=cfg.get("include_keywords"),
            exclude_keywords=cfg.get("exclude_keywords"),
            limit=5,
        )
        samples = [{"title": i["title"], "company": i["company"], "location": i["location"]} for i in items]
    else:
        samples = []

    return {
        "source_id": str(source.id),
        "source_type": source.source_type,
        "provider": cfg.get("provider") or source.source_type,
        "fetched_count": len(samples),
        "samples": samples,
    }