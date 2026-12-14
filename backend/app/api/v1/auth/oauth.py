import secrets
from fastapi import APIRouter
from fastapi.responses import RedirectResponse
from integrations.gmail import GmailAuthService

router = APIRouter()

@router.get("/google/login")
async def google_login(mode: str = "login"):
    state = f"{mode}:{secrets.token_urlsafe(16)}"
    return RedirectResponse(url=GmailAuthService.build_auth_url(state=state))