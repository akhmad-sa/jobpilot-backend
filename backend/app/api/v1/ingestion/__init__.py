# backend/app/api/v1/ingestion/__init__.py
from fastapi import APIRouter
from . import jobs, parse_url, sync

router = APIRouter(prefix="/ingestion", tags=["Ingestion"])
router.include_router(sync.router)
router.include_router(parse_url.router)
router.include_router(jobs.router)