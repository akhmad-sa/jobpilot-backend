import secrets
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import AuditLog, User
from integrations.gmail import GmailAuthService

router = APIRouter()


class InboxConsentRequest(BaseModel):
    channel: str  # "gmail" | "imap"
    accepted_readonly_scope: bool
    accepted_token_encryption: bool
    consent_version: str = "v1.0-phase2"


@router.post("/inbox-consent")
async def record_inbox_consent(
    payload: InboxConsentRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    channel = payload.channel.lower().strip()
    if channel not in {"gmail", "imap"}:
        raise HTTPException(
            status_code=400,
            detail="Kanal tidak valid. Gunakan 'gmail' atau 'imap'.",
        )

    if not (payload.accepted_readonly_scope and payload.accepted_token_encryption):
        raise HTTPException(
            status_code=400,
            detail="Seluruh poin persetujuan privasi wajib dicentang sebelum melanjutkan.",
        )

    log_entry = AuditLog(
        tenant_id=current_user.tenant_id,
        user_id=current_user.id,
        action="INBOX_SYNC_CONSENT_REQUESTED",
        entity_type="job_source",
        metadata_={
            "channel": channel,
            "consent_version": payload.consent_version,
            "accepted_readonly_scope": payload.accepted_readonly_scope,
            "accepted_token_encryption": payload.accepted_token_encryption,
            "client_ip": request.client.host if request.client else None,
        },
    )
    db.add(log_entry)
    await db.commit()
    await db.refresh(log_entry)

    response: dict = {
        "status": "consent_requested",
        "audit_id": str(log_entry.id),
        "channel": channel,
    }
    if channel == "gmail":
        state = (
            f"connect:{current_user.tenant_id}:{current_user.id}:"
            f"{log_entry.id}:{secrets.token_urlsafe(8)}"
        )
        response["redirect_url"] = GmailAuthService.build_auth_url(state=state)

    return response