-- MYD BizData Phase 5: durable ingestion, scheduling, run history and monitoring.

ALTER TABLE source_registry ADD COLUMN IF NOT EXISTS endpoint_url TEXT;

ALTER TABLE businesses
    ADD COLUMN IF NOT EXISTS attributes JSONB NOT NULL DEFAULT '{}'::jsonb;

CREATE TABLE IF NOT EXISTS extraction_schedules (
    schedule_id UUID PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES source_registry(source_id),
    interval_seconds INTEGER NOT NULL CHECK (interval_seconds >= 60),
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    next_run_at TIMESTAMPTZ NOT NULL,
    last_enqueued_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT extraction_schedules_source_unique UNIQUE (source_id)
);

CREATE TABLE IF NOT EXISTS extraction_jobs (
    job_id UUID PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES source_registry(source_id),
    schedule_id UUID REFERENCES extraction_schedules(schedule_id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    scheduled_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts >= 1),
    locked_by TEXT,
    locked_at TIMESTAMPTZ,
    run_id UUID,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS extraction_jobs_queue_idx
    ON extraction_jobs (scheduled_at, created_at) WHERE status = 'queued';
CREATE INDEX IF NOT EXISTS extraction_jobs_stale_lease_idx
    ON extraction_jobs (locked_at) WHERE status = 'running';

CREATE TABLE IF NOT EXISTS extraction_runs (
    run_id UUID PRIMARY KEY,
    job_id UUID REFERENCES extraction_jobs(job_id) ON DELETE SET NULL,
    source_id TEXT NOT NULL REFERENCES source_registry(source_id),
    status TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    attempts INTEGER NOT NULL DEFAULT 0,
    records_seen INTEGER NOT NULL DEFAULT 0,
    records_inserted INTEGER NOT NULL DEFAULT 0,
    records_updated INTEGER NOT NULL DEFAULT 0,
    records_unchanged INTEGER NOT NULL DEFAULT 0,
    error_type TEXT,
    error_message TEXT,
    duration_seconds DOUBLE PRECISION,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS extraction_runs_source_started_idx
    ON extraction_runs (source_id, started_at DESC);
CREATE INDEX IF NOT EXISTS extraction_runs_status_started_idx
    ON extraction_runs (status, started_at DESC);

CREATE TABLE IF NOT EXISTS source_health (
    source_id TEXT PRIMARY KEY REFERENCES source_registry(source_id),
    last_run_id UUID REFERENCES extraction_runs(run_id) ON DELETE SET NULL,
    last_status TEXT CHECK (last_status IN ('succeeded', 'failed')),
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    last_started_at TIMESTAMPTZ,
    last_finished_at TIMESTAMPTZ,
    last_success_at TIMESTAMPTZ,
    last_failure_at TIMESTAMPTZ,
    last_error TEXT,
    last_duration_seconds DOUBLE PRECISION,
    last_records_seen INTEGER NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS business_change_history (
    change_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    business_id UUID NOT NULL REFERENCES businesses(business_id) ON DELETE CASCADE,
    field_name TEXT NOT NULL,
    old_value JSONB,
    new_value JSONB,
    source_id TEXT NOT NULL REFERENCES source_registry(source_id),
    source_record_id TEXT,
    observed_at TIMESTAMPTZ NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS business_change_history_lookup_idx
    ON business_change_history (business_id, changed_at DESC);
CREATE INDEX IF NOT EXISTS business_change_history_source_idx
    ON business_change_history (source_id, observed_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS business_field_provenance_observation_unique
    ON business_field_provenance
       (business_id, field_name, source_id, COALESCE(source_record_id, ''), observed_at);
