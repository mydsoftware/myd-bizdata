-- MYD BizData — PostgreSQL initial schema
-- این migration فقط ساختار پایه را ایجاد می‌کند؛ اجرای آن روی دیتابیس واقعی انجام نشده است.

CREATE TABLE IF NOT EXISTS source_registry (
    source_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    homepage TEXT,
    license_id TEXT NOT NULL,
    terms_url TEXT,
    attribution TEXT,
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    reviewed_at TIMESTAMPTZ,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT source_kind_nonempty CHECK (length(trim(kind)) > 0),
    CONSTRAINT source_license_nonempty CHECK (length(trim(license_id)) > 0)
);

CREATE TABLE IF NOT EXISTS businesses (
    business_id UUID PRIMARY KEY,
    name TEXT NOT NULL,
    legal_name TEXT,
    category TEXT,
    description TEXT,
    phone TEXT,
    website TEXT,
    email TEXT,
    address TEXT,
    city TEXT,
    region TEXT,
    country_code CHAR(2),
    postal_code TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    is_active BOOLEAN,
    first_seen_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT business_name_nonempty CHECK (length(trim(name)) > 0),
    CONSTRAINT business_seen_order CHECK (last_seen_at >= first_seen_at),
    CONSTRAINT business_latitude_range CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    CONSTRAINT business_longitude_range CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
    CONSTRAINT business_coordinates_pair CHECK ((latitude IS NULL) = (longitude IS NULL))
);

CREATE INDEX IF NOT EXISTS businesses_name_idx ON businesses (lower(name));
CREATE INDEX IF NOT EXISTS businesses_location_idx ON businesses (country_code, region, city);

CREATE TABLE IF NOT EXISTS business_sources (
    business_id UUID NOT NULL REFERENCES businesses(business_id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES source_registry(source_id),
    source_record_id TEXT NOT NULL,
    source_url TEXT,
    observed_at TIMESTAMPTZ NOT NULL,
    raw_payload_hash CHAR(64),
    PRIMARY KEY (source_id, source_record_id),
    UNIQUE (business_id, source_id, source_record_id)
);

CREATE INDEX IF NOT EXISTS business_sources_business_idx ON business_sources (business_id);

CREATE TABLE IF NOT EXISTS business_field_provenance (
    provenance_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    business_id UUID NOT NULL REFERENCES businesses(business_id) ON DELETE CASCADE,
    field_name TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES source_registry(source_id),
    source_record_id TEXT,
    source_url TEXT,
    observed_at TIMESTAMPTZ NOT NULL,
    confidence DOUBLE PRECISION,
    license_id TEXT,
    CONSTRAINT provenance_confidence_range CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1)
);


CREATE INDEX IF NOT EXISTS business_field_provenance_lookup_idx
    ON business_field_provenance (business_id, field_name, observed_at DESC);
