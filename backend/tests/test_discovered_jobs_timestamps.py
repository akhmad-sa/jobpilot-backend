import uuid
from datetime import datetime, timezone
import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.core.database import get_db
from app.models import JobListing


def _make_job(
    *,
    title: str,
    provider: str,
    discovered_at: datetime,
    posted_at: str | None = None,
    email_received_at: str | None = None,
) -> JobListing:
    nd = {"provider": provider}
    if posted_at is not None:
        nd["posted_at"] = posted_at
    if email_received_at is not None:
        nd["email_received_at"] = email_received_at

    return JobListing(
        id=uuid.uuid4(),
        source_id=uuid.uuid4(),
        external_id=str(uuid.uuid4()),
        dedup_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        title=title,
        company="Test Corp",
        location="Remote",
        country_code="ID",
        is_remote=True,
        source_url="https://example.com/jobs/123",
        raw_description="Python FastAPI backend developer",
        normalized_data=nd,
        status="DISCOVERED",
        discovered_at=discovered_at,
    )


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _FakeAsyncSession:
    def __init__(self, rows):
        self._rows = rows

    async def execute(self, stmt):
        return _FakeResult(self._rows)


@pytest.mark.asyncio
async def test_discovered_jobs_include_posted_and_email_received_timestamps():
    now = datetime(2026, 12, 22, 4, 0, 0, tzinfo=timezone.utc)
    posted_iso = "2026-12-20T10:30:00+00:00"
    email_iso = "2026-12-21T08:15:00+00:00"

    sample_jobs = [
        _make_job(
            title="Senior Python Engineer (Board)",
            provider="arbeitnow",
            discovered_at=now,
            posted_at=posted_iso,
        ),
        _make_job(
            title="IT Manager Alert (Email)",
            provider="gmail",
            discovered_at=now,
            email_received_at=email_iso,
        ),
        _make_job(
            title="Legacy Job (No Source Time)",
            provider="rss",
            discovered_at=now,
        ),
    ]

    async def override_get_db():
        yield _FakeAsyncSession(sample_jobs)

    app.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            res = await client.get("/api/v1/ingestion/jobs?limit=15&offset=0")
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 200
    body = res.json()
    items = {item["title"]: item for item in body["items"]}

    # 1. Dari job board -> wajib punya posted_at
    board_job = items["Senior Python Engineer (Board)"]
    assert board_job["posted_at"] == posted_iso
    assert board_job["email_received_at"] is None
    assert "discovered_at" in board_job

    # 2. Dari email -> wajib punya email_received_at
    email_job = items["IT Manager Alert (Email)"]
    assert email_job["email_received_at"] == email_iso
    assert email_job["posted_at"] is None
    assert "discovered_at" in email_job

    # 3. Data lama tanpa timestamp sumber -> tetap aman & fallback ke discovered_at
    legacy_job = items["Legacy Job (No Source Time)"]
    assert legacy_job["posted_at"] is None
    assert legacy_job["email_received_at"] is None
    assert legacy_job["discovered_at"] is not None