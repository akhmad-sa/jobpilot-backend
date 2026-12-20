import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import JobSource, Tenant, User

router = APIRouter()
SHARED_CATALOG_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")

BOARD_PRESETS = {
    "arbeitnow": {
        "source_type": "directory",
        "default_name": "Arbeitnow (Germany & EU Tech Jobs)",
        "feed_url": "https://www.arbeitnow.com/api/job-board-api",
        "country_code": "DE",
    },
    "workinfinland": {
        "source_type": "directory",
        "default_name": "Work in Finland Jobs",
        "feed_url": "https://www.workinfinland.com/api/jobs/",
        "country_code": "FI",
    },
    "weworkremotely": {
        "source_type": "rss",
        "default_name": "We Work Remotely (Programming)",
        "feed_url": "https://weworkremotely.com/categories/remote-programming-jobs.rss",
        "country_code": None,
    },
    "linkedin": {
        "source_type": "directory",
        "default_name": "LinkedIn Public Jobs",
        "feed_url": "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search",
        "country_code": None,
    },
    "jobstreet_id": {
      "source_type": "directory",
      "default_name": "JobStreet Indonesia",
      "feed_url": "https://id.jobstreet.com",
      "country_code": "ID",
  },
  "seek_nz": {
      "source_type": "directory",
      "default_name": "SEEK New Zealand",
      "feed_url": "https://www.seek.co.nz",
      "country_code": "NZ",
  },
  "seek_au": {
      "source_type": "directory",
      "default_name": "SEEK Australia",
      "feed_url": "https://www.seek.com.au",
      "country_code": "AU",
  },
}


class DirectorySourceRequest(BaseModel):
    provider: str
    source_name: str | None = None
    feed_url: str | None = None
    include_keywords: list[str] = []
    exclude_keywords: list[str] = []
    remote_only: bool = False
    location: str = ""


async def _ensure_shared_catalog_tenant(db: AsyncSession) -> None:
    res = await db.execute(select(Tenant).where(Tenant.id == SHARED_CATALOG_TENANT_ID))
    if not res.scalar_one_or_none():
        db.add(
            Tenant(
                id=SHARED_CATALOG_TENANT_ID,
                name="Shared Job Directory Catalog",
                plan="personal",
            )
        )
        await db.flush()


@router.get("/directories/presets")
async def list_directory_presets():
    return BOARD_PRESETS


@router.post("/directories")
async def register_directory_source(
    payload: DirectorySourceRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    provider = payload.provider.lower().strip()
    preset = BOARD_PRESETS.get(provider)

    if not preset and provider != "custom_rss":
        raise HTTPException(status_code=400, detail="Provider tidak dikenali.")

    target_url = (payload.feed_url or (preset["feed_url"] if preset else "")).strip()
    if not target_url:
        raise HTTPException(status_code=400, detail="feed_url wajib diisi untuk custom_rss")

    source_type = preset["source_type"] if preset else "rss"
    source_name = (
        payload.source_name.strip()
        if payload.source_name and payload.source_name.strip()
        else (preset["default_name"] if preset else f"Custom RSS ({provider})")
    )
    new_inc = [k.strip().lower() for k in payload.include_keywords if k.strip()]
    new_exc = [k.strip().lower() for k in payload.exclude_keywords if k.strip()]

    # Cek duplikat berdasarkan feed_url maupun source_name di katalog bersama
    existing_res = await db.execute(
        select(JobSource).where(
            JobSource.source_type.in_(["directory", "rss"]),
            or_(
                JobSource.config["feed_url"].astext == target_url,
                JobSource.source_name == source_name,
            ),
        )
    )
    existing = existing_res.scalar_one_or_none()
    if existing:
        cfg = dict(existing.config or {})
        cfg["include_keywords"] = sorted(set((cfg.get("include_keywords") or []) + new_inc))
        cfg["exclude_keywords"] = sorted(set((cfg.get("exclude_keywords") or []) + new_exc))
        # Jangan kunci katalog bersama ke remote_only jika ada pengguna yang menginginkan semua tipe kerja
        cfg["remote_only"] = bool(cfg.get("remote_only")) and payload.remote_only
        existing.config = cfg
        existing.is_active = True
        await db.commit()
        return {
            "status": "connected",
            "source_id": str(existing.id),
            "source_type": existing.source_type,
            "source_name": existing.source_name,
        }

    await _ensure_shared_catalog_tenant(db)

    source = JobSource(
        tenant_id=SHARED_CATALOG_TENANT_ID,
        source_type=source_type,
        source_name=source_name,
        config={
            "provider": provider,
            "feed_url": target_url,
            "country_code": preset["country_code"] if preset else None,
            "include_keywords": new_inc,
            "exclude_keywords": new_exc,
            "remote_only": payload.remote_only,
            "location": payload.location.strip(),
        },
        is_active=True,
    )
    db.add(source)
    await db.commit()
    return {
        "status": "connected",
        "source_id": str(source.id),
        "source_type": source.source_type,
        "source_name": source.source_name,
    }