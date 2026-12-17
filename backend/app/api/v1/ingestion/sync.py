import uuid
from datetime import datetime, timezone, timedelta
import jwt
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.api.v1.integrations.rules import DEFAULT_EXCLUDE_KEYWORDS, DEFAULT_INCLUDE_KEYWORDS
from app.core.config import settings
from app.core.database import get_db
from app.models import AuditLog, JobListing, JobSource, User
from app.services.ingestion import clean_html, compute_dedup_hash, parse_email_to_job_item
from integrations.directories import ArbeitnowAdapter, WorkInFinlandAdapter, LinkedInGuestAdapter, NormalizedJobItem, RssJobBoardAdapter
from integrations.gmail import GmailAuthService, GmailFetcherService
from integrations.imap import ImapIngestionClient

router = APIRouter()
optional_bearer = HTTPBearer(auto_error=False)

DIRECTORY_ADAPTERS = {
    "arbeitnow": ArbeitnowAdapter,
    "workinfinland": WorkInFinlandAdapter,
    "linkedin": LinkedInGuestAdapter,
}
logger = logging.getLogger(__name__)

LINKEDIN_COOLDOWN_HOURS = 6


async def _get_optional_user(
    creds: HTTPAuthorizationCredentials | None = Depends(optional_bearer),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    if not creds or not creds.credentials:
        return None
    try:
        payload = jwt.decode(creds.credentials, settings.SECRET_KEY, algorithms=["HS256"])
        user_id = uuid.UUID(str(payload.get("sub")))
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token sesi tidak valid atau kedaluwarsa.",
        )

    res = await db.execute(select(User).where(User.id == user_id, User.is_active.is_(True)))
    user = res.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Pengguna tidak ditemukan atau nonaktif.",
        )
    return user


@router.post("/sync-all")
async def sync_all_sources(
    current_user: User | None = Depends(_get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    # Ambil daftar tenant_id yang telah memberikan persetujuan eksplisit untuk membaca inbox
    consent_stmt = select(AuditLog.tenant_id).where(
        AuditLog.action == "INBOX_SYNC_CONSENT_GRANTED",
        AuditLog.tenant_id.is_not(None),
    )
    if current_user:
        consent_stmt = consent_stmt.where(AuditLog.tenant_id == current_user.tenant_id)

    consented_tenant_ids = set((await db.execute(consent_stmt)).scalars().all())

    # Sumber publik (directory & rss) selalu disinkronkan;
    # Sumber inbox (gmail & imap) hanya disinkronkan jika sudah opt-in consent (& milik tenant aktif bila dipicu user)
    public_sources_cond = JobSource.source_type.in_(["directory", "rss"])
    if consented_tenant_ids:
        inbox_conditions = [
            JobSource.source_type.in_(["gmail", "imap"]),
            JobSource.tenant_id.in_(consented_tenant_ids),
        ]
        if current_user:
            inbox_conditions.append(JobSource.tenant_id == current_user.tenant_id)

        visibility_cond = or_(public_sources_cond, and_(*inbox_conditions))
    else:
        visibility_cond = public_sources_cond

    sources = (
        await db.execute(
            select(JobSource).where(
                JobSource.is_active.is_(True),
                visibility_cond,
            )
        )
    ).scalars().all()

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
            adapter_cls = DIRECTORY_ADAPTERS[provider]
            kwargs = {
                "api_url": cfg.get("feed_url"),
                "include_keywords": include_kw,
                "exclude_keywords": exclude_kw,
                "remote_only": cfg.get("remote_only", False),
            }
            if provider == "linkedin":
                allowed, remaining_sec = await _try_acquire_linkedin_slot(
                    db, source, cooldown_hours=int(cfg.get("cooldown_hours", LINKEDIN_COOLDOWN_HOURS))
                )
                if not allowed:
                    mins = max(1, remaining_sec // 60)
                    logger.info(
                        "LinkedIn source '%s' masih dalam masa cooldown (%s menit tersisa). Dilewati.",
                        source.source_name,
                        mins,
                    )
                    continue
                kwargs["location"] = cfg.get("location", "")
            normalized_items = await adapter_cls.fetch_jobs(**kwargs)
            if provider == "linkedin":
                updated_cfg = dict(source.config or {})
                updated_cfg["last_status"] = "ok" if normalized_items else "empty_or_limited"
                updated_cfg["last_result_count"] = len(normalized_items)
                source.config = updated_cfg
                flag_modified(source, "config")
                await db.commit()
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
                parsed = parse_email_to_job_item(
                    msg, source.source_type, include_kw, exclude_kw, strict_label
                )
                if parsed:
                    items.append(parsed)

        total_fetched += len(items)

        for item in items:
            d_hash = compute_dedup_hash(item["company"], item["title"], item["raw_description"])
            exists = (
                await db.execute(select(JobListing).where(JobListing.dedup_hash == d_hash))
            ).scalar_one_or_none()
            if exists:
                total_duplicates += 1
                continue

            db.add(
                JobListing(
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
                )
            )
            total_inserted += 1

        source.last_synced_at = datetime.now(timezone.utc)

    await db.commit()
    return {
        "sources_processed": len(sources),
        "items_fetched": total_fetched,
        "new_jobs_discovered": total_inserted,
        "duplicates_skipped": total_duplicates,
    }


def _parse_iso_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


async def _try_acquire_linkedin_slot(
    db, source: JobSource, cooldown_hours: int = LINKEDIN_COOLDOWN_HOURS
) -> tuple[bool, int]:
    """
    First-come-first-serve lock untuk provider 'linkedin' (shared di tabel job_sources).
    Mengembalikan (diizinkan, sisa_detik_cooldown).
    """
    now = datetime.now(timezone.utc)

    # Kunci baris source di PostgreSQL agar 2 request paralel tidak sama-sama lolos
    res = await db.execute(
        select(JobSource).where(JobSource.id == source.id).with_for_update()
    )
    locked_source = res.scalar_one()
    cfg = dict(locked_source.config or {})

    # Cek cooldown pada source ini
    cooldown_until = _parse_iso_utc(cfg.get("cooldown_until"))
    if cooldown_until and cooldown_until > now:
        remaining = int((cooldown_until - now).total_seconds())
        return False, remaining

    # First-come-first-serve: langsung pesan slot & commit sebelum HTTP call
    next_allowed = now + timedelta(hours=cooldown_hours)
    cfg["cooldown_hours"] = cooldown_hours
    cfg["last_attempt_at"] = now.isoformat()
    cfg["cooldown_until"] = next_allowed.isoformat()
    cfg["last_status"] = "in_progress"

    locked_source.config = cfg
    flag_modified(locked_source, "config")
    await db.commit()
    return True, 0