import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import JobSource
from integrations.imap import ImapIngestionClient

router = APIRouter()
DEFAULT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


class ImapConnectRequest(BaseModel):
    source_name: str
    host: str
    port: int = 993
    username: EmailStr
    password: str


@router.post("/imap")
async def connect_imap_source(payload: ImapConnectRequest, db: AsyncSession = Depends(get_db)):
    client = ImapIngestionClient(
        host=payload.host,
        port=payload.port,
        username=payload.username,
        secret=payload.password,
    )
    if not client.test_connection():
        raise HTTPException(status_code=400, detail="Gagal terhubung ke server IMAP. Periksa host, port, atau App Password.")

    source = JobSource(
        tenant_id=DEFAULT_TENANT_ID,
        source_type="imap",
        source_name=payload.source_name,
        config={
            "host": payload.host,
            "port": payload.port,
            "username": payload.username,
            "password": payload.password,
            "watch_labels": ["INBOX"],
            "include_keywords": [],
            "exclude_keywords": [],
            "strict_label_only": False,
        },
        is_active=True,
    )
    db.add(source)
    await db.commit()
    await db.refresh(source)

    return {
        "status": "connected",
        "source_id": str(source.id),
        "source_name": source.source_name,
    }