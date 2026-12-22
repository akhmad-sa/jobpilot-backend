ALTER TABLE job_listings
    ADD COLUMN IF NOT EXISTS posted_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS email_received_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_job_listings_sorted_dates
    ON job_listings (COALESCE(posted_at, email_received_at, discovered_at) DESC);