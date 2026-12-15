from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import JobListing

router = APIRouter()


@router.get("/jobs")
async def list_discovered_jobs(limit: int = 30, db: AsyncSession = Depends(get_db)):
    jobs = (await db.execute(select(JobListing).order_by(JobListing.discovered_at.desc()).limit(limit))).scalars().all()
    return [
        {
            "id": str(j.id),
            "title": j.title,
            "company": j.company,
            "location": j.location,
            "country_code": j.country_code,
            "is_remote": j.is_remote,
            "source_url": j.source_url,
            "provider": (j.normalized_data or {}).get("provider"),
            "user_labels": (j.normalized_data or {}).get("user_labels", []),
            "status": j.status,
            "discovered_at": j.discovered_at,
        }
        for j in jobs
    ]