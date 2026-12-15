from fastapi import APIRouter
from . import consent, gmail, imap, rules, sources, directories

router = APIRouter(prefix="/integrations", tags=["Integrations"])
router.include_router(consent.router)
router.include_router(gmail.router)
router.include_router(imap.router)
router.include_router(sources.router)
router.include_router(rules.router)
router.include_router(directories.router)