CREATE TABLE IF NOT EXISTS user_source_subscriptions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    source_id UUID NOT NULL REFERENCES job_sources(id) ON DELETE CASCADE,
    include_keywords JSONB NOT NULL DEFAULT '[]'::jsonb,
    exclude_keywords JSONB NOT NULL DEFAULT '[]'::jsonb,
    locations JSONB NOT NULL DEFAULT '[]'::jsonb, -- siap untuk multi-lokasi & kota
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, source_id)
);

CREATE INDEX IF NOT EXISTS idx_user_source_subs_tenant_active
    ON user_source_subscriptions (tenant_id, is_active);