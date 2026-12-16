import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import AuditLog, JobSource, User
from integrations.directories import ArbeitnowAdapter, RssJobBoardAdapter
from integrations.gmail import GmailAuthService, GmailFetcherService
from integrations.imap import ImapIngestionClient
from app.api.v1.ingestion.sync import DIRECTORY_ADAPTERS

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


async def _has_inbox_consent(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    res = await db.execute(
        select(AuditLog.id)
        .where(
            AuditLog.tenant_id == tenant_id,
            AuditLog.action == "INBOX_SYNC_CONSENT_GRANTED",
        )
        .limit(1)
    )
    return res.scalar_one_or_none() is not None


@router.get("/sources")
async def list_sources(
    source_type: str | None = Query(
        default=None,
        description="Filter berdasarkan tipe sumber: gmail, imap, directory, atau rss",
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    has_consent = await _has_inbox_consent(db, current_user.tenant_id)

    # Katalog job board (directory & rss) terbuka untuk semua pengguna;
    # sumber email (gmail & imap) hanya muncul jika milik tenant ini & sudah opt-in consent
    public_sources = JobSource.source_type.in_(["directory", "rss"])
    if has_consent:
        visibility_filter = or_(
            public_sources,
            and_(
                JobSource.source_type.in_(["gmail", "imap"]),
                JobSource.tenant_id == current_user.tenant_id,
            ),
        )
    else:
        visibility_filter = public_sources

    conditions = [visibility_filter]
    if source_type:
        conditions.append(JobSource.source_type == source_type.strip().lower())

    stmt = (
        select(JobSource)
        .where(and_(*conditions))
        .order_by(JobSource.created_at.desc())
    )
    res = await db.execute(stmt)
    sources = res.scalars().all()
    return [_serialize_source(s) for s in sources]


@router.post("/sources/{source_id}/test-sync")
async def test_sync_source(
    source_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(JobSource).where(JobSource.id == source_id))
    source = res.scalar_one_or_none()
    if not source:
        raise HTTPException(status_code=404, detail="Sumber tidak ditemukan")

    # Cegah akses test-sync ke inbox Gmail/IMAP milik tenant lain atau tanpa consent
    if source.source_type in {"gmail", "imap"}:
        if source.tenant_id != current_user.tenant_id:
            raise HTTPException(
                status_code=403,
                detail="Anda tidak memiliki akses ke sumber kotak masuk ini.",
            )
        if not await _has_inbox_consent(db, current_user.tenant_id):
            raise HTTPException(
                status_code=403,
                detail="Persetujuan sinkronisasi kotak masuk (opt-in consent) belum diberikan.",
            )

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
                raise HTTPException(
                    status_code=401,
                    detail="Token Gmail kedaluwarsa, silakan hubungkan ulang inbox",
                )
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
            {
                "subject": m.get("subject"),
                "sender": m.get("sender"),
                "matched_labels": m.get("matched_labels", []),
            }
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
        samples = [
            {"subject": m.get("subject"), "sender": m.get("sender")}
            for m in messages
        ]
    elif source.source_type == "directory" and cfg.get("provider") in DIRECTORY_ADAPTERS:
        items = await DIRECTORY_ADAPTERS[cfg["provider"]].fetch_jobs(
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
        samples = [
            {"title": i["title"], "company": i["company"], "location": i["location"]}
            for i in items
        ]
    else:
        samples = []

    return {
        "source_id": str(source.id),
        "source_type": source.source_type,
        "provider": cfg.get("provider") or source.source_type,
        "fetched_count": len(samples),
        "samples": samples,
    }