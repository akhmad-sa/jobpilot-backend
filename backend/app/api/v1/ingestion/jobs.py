import uuid
from fastapi import APIRouter, Depends, Query
from sqlalchemy import Text, and_, case, cast, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import AuditLog, JobListing, JobSource, User

router = APIRouter()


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

    filters = [visibility_cond]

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

    order_clauses.append(JobListing.discovered_at.desc())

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
                "provider": (j.normalized_data or {}).get("provider"),
                "user_labels": (j.normalized_data or {}).get("user_labels", []),
                "status": j.status,
                "discovered_at": j.discovered_at,
            }
            for j in items
        ],
        "has_more": has_more,
        "next_offset": offset + len(items),
    }