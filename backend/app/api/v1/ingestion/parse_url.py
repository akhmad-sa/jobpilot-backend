from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, HttpUrl
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import JobListing
from app.services.ingestion import compute_dedup_hash
from integrations.directories import SingleJobUrlParser

router = APIRouter()


class ParseUrlRequest(BaseModel):
    url: HttpUrl


@router.post("/parse-url")
async def parse_single_job_url(payload: ParseUrlRequest, db: AsyncSession = Depends(get_db)):
    try:
        item = await SingleJobUrlParser.parse_url(str(payload.url))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gagal mengekstrak halaman lowongan: {exc}")

    d_hash = compute_dedup_hash(item["company"], item["title"], item["raw_description"])
    existing = (await db.execute(select(JobListing).where(JobListing.dedup_hash == d_hash))).scalar_one_or_none()
    if existing:
        return {"status": "duplicate", "job_id": str(existing.id), "title": existing.title}

    listing = JobListing(
        source_id=None,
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
    db.add(listing)
    await db.commit()
    return {"status": "discovered", "job_id": str(listing.id), "title": listing.title, "company": listing.company}