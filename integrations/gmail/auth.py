from urllib.parse import urlencode
import httpx
from app.core.config import settings


class GmailAuthService:
    AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
    USERINFO_ENDPOINT = "https://www.googleapis.com/oauth2/v3/userinfo"

    LOGIN_SCOPES = [
        "openid",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/userinfo.profile",
    ]

    CONNECT_INBOX_SCOPES = [
        "openid",
        "https://www.googleapis.com/auth/userinfo.email",
        "https://www.googleapis.com/auth/userinfo.profile",
        "https://www.googleapis.com/auth/gmail.readonly",
    ]

    @classmethod
    def build_auth_url(cls, state: str) -> str:
        mode = state.split(":", 1)[0] if ":" in state else "login"
        scopes = cls.CONNECT_INBOX_SCOPES if mode == "connect" else cls.LOGIN_SCOPES

        params = {
            "client_id": settings.GMAIL_CLIENT_ID,
            "redirect_uri": settings.GMAIL_REDIRECT_URI,
            "response_type": "code",
            "scope": " ".join(scopes),
            "access_type": "offline",
            "prompt": "consent" if mode == "connect" else "select_account",
            "state": state,
        }
        return f"{cls.AUTH_ENDPOINT}?{urlencode(params)}"

    @classmethod
    async def exchange_code_for_tokens(cls, code: str) -> dict:
        payload = {
            "code": code,
            "client_id": settings.GMAIL_CLIENT_ID,
            "client_secret": settings.GMAIL_CLIENT_SECRET,
            "redirect_uri": settings.GMAIL_REDIRECT_URI,
            "grant_type": "authorization_code",
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.post(cls.TOKEN_ENDPOINT, data=payload)
            if not res.is_success:
                raise RuntimeError(f"Google Token Error ({res.status_code}): {res.text}")
            return res.json()

    @classmethod
    async def refresh_token(cls, refresh_token: str) -> dict:
        payload = {
            "refresh_token": refresh_token,
            "client_id": settings.GMAIL_CLIENT_ID,
            "client_secret": settings.GMAIL_CLIENT_SECRET,
            "grant_type": "refresh_token",
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.post(cls.TOKEN_ENDPOINT, data=payload)
            if not res.is_success:
                raise RuntimeError(f"Google Refresh Error ({res.status_code}): {res.text}")
            return res.json()

    @classmethod
    async def get_user_info(cls, access_token: str) -> dict:
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.get(
                cls.USERINFO_ENDPOINT,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            res.raise_for_status()
            return res.json()