from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.integrations.rules import DEFAULT_EXCLUDE_KEYWORDS, DEFAULT_INCLUDE_KEYWORDS
from app.core.database import get_db
from app.models import JobListing, JobSource
from app.services.ingestion import clean_html, compute_dedup_hash, parse_email_to_job_item
from integrations.directories import ArbeitnowAdapter, NormalizedJobItem, RssJobBoardAdapter
from integrations.gmail import GmailAuthService, GmailFetcherService
from integrations.imap import ImapIngestionClient

router = APIRouter()

DIRECTORY_ADAPTERS = {
    "arbeitnow": ArbeitnowAdapter,
}


@router.post("/sync-all")
async def sync_all_sources(db: AsyncSession = Depends(get_db)):
    sources = (await db.execute(select(JobSource).where(JobSource.is_active.is_(True)))).scalars().all()

    total_fetched = 0
    total_inserted = 0
    total_duplicates = 0

    for source in sources:
        cfg = dict(source.config or {})
        provider = cfg.get("provider", "")
        include_kw = cfg.get("include_keywords") or DEFAULT_INCLUDE_KEYWORDS
        exclude_kw = cfg.get("exclude_keywords") or DEFAULT_EXCLUDE_KEYWORDS
        items: list[NormalizedJobItem] = []

        if source.source_type == "directory" and provider in DIRECTORY_ADAPTERS:
            items = await DIRECTORY_ADAPTERS[provider].fetch_jobs(
                api_url=cfg.get("feed_url"),
                include_keywords=include_kw,
                exclude_keywords=exclude_kw,
                remote_only=cfg.get("remote_only", False),
            )
        elif source.source_type == "rss" and cfg.get("feed_url"):
            items = await RssJobBoardAdapter.fetch_feed(
                feed_url=cfg["feed_url"],
                provider_name=provider or "rss",
                default_country_code=cfg.get("country_code"),
                include_keywords=include_kw,
                exclude_keywords=exclude_kw,
            )
        elif source.source_type in {"gmail", "imap"}:
            watch_labels = cfg.get("watch_labels", [])
            strict_label = cfg.get("strict_label_only", False)
            raw_emails = []

            if source.source_type == "gmail":
                try:
                    raw_emails = await GmailFetcherService.fetch_messages(
                        access_token=cfg["access_token"],
                        watch_labels=watch_labels,
                        include_keywords=include_kw,
                        max_results=15,
                    )
                except Exception:
                    if cfg.get("refresh_token"):
                        refreshed = await GmailAuthService.refresh_token(cfg["refresh_token"])
                        cfg["access_token"] = refreshed["access_token"]
                        source.config = cfg
                        raw_emails = await GmailFetcherService.fetch_messages(
                            access_token=cfg["access_token"],
                            watch_labels=watch_labels,
                            include_keywords=include_kw,
                            max_results=15,
                        )
            else:
                client = ImapIngestionClient(
                    host=cfg["host"],
                    port=cfg.get("port", 993),
                    username=cfg["username"],
                    secret=cfg["password"],
                )
                raw_emails = client.fetch_unread_messages(limit=15)

            for msg in raw_emails:
                msg["clean_body"] = clean_html(msg.get("body", ""))
                parsed = parse_email_to_job_item(msg, source.source_type, include_kw, exclude_kw, strict_label)
                if parsed:
                    items.append(parsed)

        total_fetched += len(items)

        for item in items:
            d_hash = compute_dedup_hash(item["company"], item["title"], item["raw_description"])
            exists = (await db.execute(select(JobListing).where(JobListing.dedup_hash == d_hash))).scalar_one_or_none()
            if exists:
                total_duplicates += 1
                continue

            db.add(JobListing(
                source_id=source.id,
                external_id=item["external_id"],
                dedup_hash=d_hash,
                title=item["title"],
                company=item["company"],
                location=item["location"],
                country_code=item["country_code"],
                is_remote=item["is_remote"],
                source_url=item["source_url"],
                raw_description=item["raw_description"],
                normalized_data=item["normalized_data"],
                status="DISCOVERED",
            ))
            total_inserted += 1

        source.last_synced_at = datetime.now(timezone.utc)

    await db.commit()
    return {
        "sources_processed": len(sources),
        "items_fetched": total_fetched,
        "new_jobs_discovered": total_inserted,
        "duplicates_skipped": total_duplicates,
    }