import base64
from urllib.parse import urlencode
import httpx
from app.core.config import settings

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"


class GmailOAuthClient:
    """Konektor mandiri untuk Google OAuth2 Login & Gmail REST API."""

    @staticmethod
    def build_auth_url(state: str, include_gmail_scope: bool = True) -> str:
        scopes = ["openid", "email", "profile"]
        if include_gmail_scope:
            scopes.append("https://www.googleapis.com/auth/gmail.readonly")

        params = {
            "client_id": settings.GMAIL_CLIENT_ID,
            "redirect_uri": settings.GMAIL_REDIRECT_URI,
            "response_type": "code",
            "scope": " ".join(scopes),
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"

    @staticmethod
    async def exchange_code(code: str) -> dict:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": settings.GMAIL_CLIENT_ID,
                    "client_secret": settings.GMAIL_CLIENT_SECRET,
                    "redirect_uri": settings.GMAIL_REDIRECT_URI,
                    "grant_type": "authorization_code",
                },
            )
            resp.raise_for_status()
            return resp.json()

    @staticmethod
    async def get_user_profile(access_token: str) -> dict:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                GOOGLE_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            resp.raise_for_status()
            return resp.json()

    @staticmethod
    async def refresh_access_token(refresh_token: str) -> dict:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": settings.GMAIL_CLIENT_ID,
                    "client_secret": settings.GMAIL_CLIENT_SECRET,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            resp.raise_for_status()
            return resp.json()

    @staticmethod
    async def fetch_job_emails(
        access_token: str,
        query: str = "newer_than:7d (job OR career OR hiring OR lowongan OR vacancy)",
        max_results: int = 10,
    ) -> list[dict]:
        headers = {"Authorization": f"Bearer {access_token}"}
        messages = []
        async with httpx.AsyncClient(timeout=20.0) as client:
            list_resp = await client.get(
                f"{GMAIL_API_BASE}/messages",
                headers=headers,
                params={"q": query, "maxResults": max_results},
            )
            list_resp.raise_for_status()
            items = list_resp.json().get("messages", [])

            for item in items:
                msg_resp = await client.get(
                    f"{GMAIL_API_BASE}/messages/{item['id']}",
                    headers=headers,
                    params={"format": "full"},
                )
                if msg_resp.status_code != 200:
                    continue
                payload = msg_resp.json()
                hdrs = {
                    h["name"].lower(): h["value"]
                    for h in payload.get("payload", {}).get("headers", [])
                }
                body = GmailOAuthClient._extract_body(payload.get("payload", {}))
                messages.append(
                    {
                        "external_id": item["id"],
                        "subject": hdrs.get("subject", "(No Subject)"),
                        "sender": hdrs.get("from", ""),
                        "body": body or payload.get("snippet", ""),
                    }
                )
        return messages

    @staticmethod
    def _extract_body(part: dict) -> str:
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            return base64.urlsafe_b64decode(part["body"]["data"]).decode(
                "utf-8", errors="ignore"
            )
        for sub in part.get("parts", []):
            text = GmailOAuthClient._extract_body(sub)
            if text:
                return text
        return ""