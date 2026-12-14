from fastapi import APIRouter
from . import login, oauth, session

router = APIRouter(prefix="/auth", tags=["Auth"])
router.include_router(login.router)
router.include_router(oauth.router)
router.include_router(session.router)