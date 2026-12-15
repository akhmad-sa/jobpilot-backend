import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import JobSource

router = APIRouter()
DEFAULT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")

BOARD_PRESETS = {
    "arbeitnow": {
        "source_type": "directory",
        "default_name": "Arbeitnow (Germany & EU Tech Jobs)",
        "feed_url": "https://www.arbeitnow.com/api/job-board-api",
        "country_code": "DE",
    },
    "workinfinland": {
        "source_type": "rss",
        "default_name": "Work in Finland Jobs",
        "feed_url": "https://www.workinfinland.com/en/open-jobs/rss/",
        "country_code": "FI",
    },
    "weworkremotely": {
        "source_type": "rss",
        "default_name": "We Work Remotely (Programming)",
        "feed_url": "https://weworkremotely.com/categories/remote-programming-jobs.rss",
        "country_code": None,
    },
}


class DirectorySourceRequest(BaseModel):
    provider: str
    source_name: str | None = None
    feed_url: str | None = None
    include_keywords: list[str] = []
    exclude_keywords: list[str] = []
    remote_only: bool = False


@router.get("/directories/presets")
async def list_directory_presets():
    return BOARD_PRESETS


@router.post("/directories")
async def register_directory_source(payload: DirectorySourceRequest, db: AsyncSession = Depends(get_db)):
    provider = payload.provider.lower().strip()
    preset = BOARD_PRESETS.get(provider)

    raw_feed_url = (payload.feed_url or "").strip()
    if provider != "custom_rss" and preset:
        # Gunakan URL dari payload hanya jika valid http/https, selain itu pakai preset
        target_url = raw_feed_url if raw_feed_url.startswith(("http://", "https://")) else preset["feed_url"]
    else:
        target_url = raw_feed_url

    if not target_url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="feed_url wajib berupa URL http/https yang valid")

    source = JobSource(
        tenant_id=DEFAULT_TENANT_ID,
        source_type=preset["source_type"] if preset else "rss",
        source_name=payload.source_name or (preset["default_name"] if preset else f"Custom RSS ({provider})"),
        config={
            "provider": provider,
            "feed_url": target_url,
            "country_code": preset["country_code"] if preset else None,
            "include_keywords": [k.strip().lower() for k in payload.include_keywords if k.strip()],
            "exclude_keywords": [k.strip().lower() for k in payload.exclude_keywords if k.strip()],
            "remote_only": payload.remote_only,
        },
        is_active=True,
    )
    db.add(source)
    await db.commit()
    await db.refresh(source)

    return {
        "status": "connected",
        "source_id": str(source.id),
        "source_type": source.source_type,
        "source_name": source.source_name,
        "feed_url": target_url,
    }