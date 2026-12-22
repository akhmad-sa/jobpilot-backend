import uuid
from fastapi import APIRouter, Depends, Query
from sqlalchemy import Text, and_, case, cast, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import AuditLog, JobListing, JobSource, User

router = APIRouter()

# Pola judul email digest lama & email status lamaran non-lowongan (PostgreSQL ~* regex)
DIGEST_TITLE_REGEX = (
    r"(^\d+\s+new\s+jobs?\s+|\+\s*\d+\s+new\s+jobs?"
    r"|thank you for applying|update on your application|hired near you)"
)


def _format_description_preview(raw: str | None, max_chars: int = 380) -> str:
    if not raw:
        return ""
    cleaned = " ".join(raw.split())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[:max_chars].rsplit(" ", 1)[0] + "..."


@router.get("/jobs")
async def list_discovered_jobs(
    q: str | None = Query(default=None, description="Keyword pencarian (judul, perusahaan, skill)"),
    job_source: str | None = Query(default=None, description="UUID source_id, nama provider (arbeitnow/gmail/rss), atau 'manual'"),
    job_type: str | None = Query(default=None, description="Filter tipe kerja: remote | hybrid | onsite"),
    limit: int = Query(default=15, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # 0. Cek apakah user ini telah memberikan opt-in consent eksplisit untuk sinkronisasi inbox
    consent_res = await db.execute(
        select(AuditLog.id)
        .where(
            AuditLog.tenant_id == current_user.tenant_id,
            AuditLog.action == "INBOX_SYNC_CONSENT_GRANTED",
        )
        .limit(1)
    )
    has_inbox_consent = consent_res.scalar_one_or_none() is not None

    # Katalog job board (directory, rss) & manual public URL terbuka untuk semua user;
    # Hasil inbox (gmail & imap) diisolasi ketat hanya untuk tenant pemilik yang sudah opt-in
    public_source_cond = or_(
        JobSource.source_type.in_(["directory", "rss"]),
        JobListing.source_id.is_(None),
    )

    if has_inbox_consent:
        private_inbox_cond = and_(
            JobSource.source_type.in_(["gmail", "imap"]),
            JobSource.tenant_id == current_user.tenant_id,
            JobSource.is_active.is_(True),
        )
        visibility_cond = or_(public_source_cond, private_inbox_cond)
    else:
        visibility_cond = public_source_cond

    # Sembunyikan baris lama yang masih berupa judul email rangkuman / status lamaran
    # langsung di level SQL agar paginasi (offset, limit, has_more) tetap akurat
    not_legacy_digest_cond = or_(
        func.coalesce(JobListing.normalized_data["is_digest_item"].astext, "false") == "true",
        not_(JobListing.title.op("~*")(DIGEST_TITLE_REGEX)),
    )

    filters = [visibility_cond, not_legacy_digest_cond]

    # 1. Filter Job Source (mendukung UUID source_id + fallback provider, nama provider, atau manual URL)
    if job_source and job_source.strip().lower() != "all":
        src_val = job_source.strip()
        if src_val.lower() == "manual":
            filters.append(JobListing.source_id.is_(None))
        else:
            try:
                src_uuid = uuid.UUID(src_val)
                src_obj = (await db.execute(select(JobSource).where(JobSource.id == src_uuid))).scalar_one_or_none()
                provider_name = ((src_obj.config or {}).get("provider") or src_obj.source_type) if src_obj else None

                if provider_name:
                    filters.append(
                        or_(
                            JobListing.source_id == src_uuid,
                            func.lower(JobListing.normalized_data["provider"].astext) == provider_name.lower(),
                        )
                    )
                else:
                    filters.append(JobListing.source_id == src_uuid)
            except ValueError:
                filters.append(
                    func.lower(JobListing.normalized_data["provider"].astext) == src_val.lower()
                )

    # 2. Filter Job Type (remote, hybrid, onsite)
    if job_type and job_type.strip().lower() != "all":
        jt = job_type.strip().lower()
        hybrid_cond = or_(
            func.lower(JobListing.normalized_data["work_mode"].astext) == "hybrid",
            JobListing.title.ilike("%hybrid%"),
            JobListing.raw_description.ilike("%hybrid%"),
        )
        if jt == "remote":
            filters.append(or_(JobListing.is_remote.is_(True), JobListing.title.ilike("%remote%")))
        elif jt == "hybrid":
            filters.append(hybrid_cond)
        elif jt == "onsite":
            filters.append(and_(JobListing.is_remote.is_(False), not_(hybrid_cond)))

    # 3. Keyword Matching First + Discovery Date Descending
    order_clauses = []
    if q and q.strip():
        kw = f"%{q.strip()}%"
        filters.append(
            or_(
                JobListing.title.ilike(kw),
                JobListing.company.ilike(kw),
                JobListing.raw_description.ilike(kw),
                cast(JobListing.normalized_data, Text).ilike(kw),
            )
        )
        keyword_rank = case(
            (JobListing.title.ilike(kw), 0),
            (JobListing.company.ilike(kw), 1),
            else_=2,
        )
        order_clauses.append(keyword_rank.asc())

    #order_clauses.append(JobListing.discovered_at.desc())
    order_clauses.append(
        func.coalesce(
            JobListing.posted_at,
            JobListing.email_received_at,
            JobListing.discovered_at,
        ).desc()
    )

    stmt = (
        select(JobListing)
        .outerjoin(JobSource, JobListing.source_id == JobSource.id)
        .where(and_(*filters))
        .order_by(*order_clauses)
        .offset(offset)
        .limit(limit + 1)
    )
    rows = (await db.execute(stmt)).scalars().all()

    has_more = len(rows) > limit
    items = rows[:limit]

    def _infer_job_type(job: JobListing) -> str:
        nd = job.normalized_data or {}
        if nd.get("work_mode"):
            return str(nd["work_mode"]).lower()
        text_probe = f"{job.title} {job.raw_description[:300]}".lower()
        if "hybrid" in text_probe:
            return "hybrid"
        if job.is_remote or "remote" in text_probe:
            return "remote"
        return "onsite"

    # Hitung metrik global sesuai hak akses user (tanpa terpotong limit/offset)
    total_stmt = (
        select(
            func.count(JobListing.id).label("total"),
            func.count(JobListing.id)
            .filter(
                or_(
                    JobListing.is_remote.is_(True),
                    JobListing.title.ilike("%remote%"),
                )
            )
            .label("remote_total"),
            func.count(JobListing.id)
            .filter(JobListing.status == "DISCOVERED")
            .label("ready_for_scoring"),
        )
        .outerjoin(JobSource, JobListing.source_id == JobSource.id)
        .where(visibility_cond)
    )
    summary_row = (await db.execute(total_stmt)).one()
    total_jobs_count = summary_row.total or 0
    remote_jobs_count = summary_row.remote_total or 0
    ready_scoring_count = summary_row.ready_for_scoring or 0

    return {
        "items": [
            {
                "id": str(j.id),
                "title": j.title,
                "company": j.company,
                "location": j.location,
                "country_code": j.country_code,
                "is_remote": j.is_remote,
                "job_type": _infer_job_type(j),
                "source_url": j.source_url,
                "description_preview": _format_description_preview(j.raw_description, max_chars=380),
                "raw_description": (j.raw_description or "").strip(),
                "salary": (
                    (j.normalized_data or {}).get("salary")
                    or (j.normalized_data or {}).get("salary_raw")
                    or (j.normalized_data or {}).get("salary_range")
                ),
                "employment_type": (j.normalized_data or {}).get("employment_type"),
                "visa_sponsorship_hint": bool((j.normalized_data or {}).get("visa_sponsorship_hint", False)),
                "tags": (j.normalized_data or {}).get("tags") or [],
                "provider": (j.normalized_data or {}).get("provider"),
                "enrichment_status": (j.normalized_data or {}).get("enrichment_status"),
                "user_labels": (j.normalized_data or {}).get("user_labels", []),
                "status": j.status,
                "posted_at": j.posted_at,
                "email_received_at": j.email_received_at,
                "discovered_at": j.discovered_at,
            }
            for j in items
        ],
        "has_more": has_more,
        "next_offset": offset + len(items),
        "total_count": total_jobs_count,
        "remote_count": remote_jobs_count,
        "ready_for_scoring_count": ready_scoring_count,
    }