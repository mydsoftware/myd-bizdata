-- Divar discovery and consent ledger; discovery rows never contain contact values.
CREATE TABLE IF NOT EXISTS divar_ad_discoveries (
    ad_id TEXT PRIMARY KEY,
    ad_url TEXT NOT NULL,
    title TEXT,
    advertiser_id TEXT,
    city TEXT,
    first_seen_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL,
    payload_sha256 CHAR(64),
    contact_status TEXT NOT NULL DEFAULT 'phone_unavailable'
      CHECK (contact_status IN ('phone_unavailable','consent_required','consented_contact','not_applicable')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS divar_ad_discoveries_advertiser_idx
  ON divar_ad_discoveries (advertiser_id,last_seen_at DESC);

CREATE TABLE IF NOT EXISTS divar_contact_consents (
    grant_id UUID PRIMARY KEY,
    scope TEXT NOT NULL CHECK (scope IN ('ad','advertiser')),
    ad_id TEXT REFERENCES divar_ad_discoveries(ad_id) ON DELETE CASCADE,
    advertiser_id TEXT,
    evidence_ref TEXT NOT NULL CHECK (length(btrim(evidence_ref)) > 0),
    granted_at TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ,
    include_future_ads BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK ((scope='ad' AND ad_id IS NOT NULL AND advertiser_id IS NULL AND include_future_ads=FALSE)
       OR (scope='advertiser' AND advertiser_id IS NOT NULL AND ad_id IS NULL)),
    CHECK (expires_at IS NULL OR expires_at > granted_at),
    CHECK (revoked_at IS NULL OR revoked_at >= granted_at)
);
CREATE INDEX IF NOT EXISTS divar_contact_consents_ad_idx
  ON divar_contact_consents (ad_id,granted_at DESC) WHERE revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS divar_contact_consents_advertiser_idx
  ON divar_contact_consents (advertiser_id,granted_at DESC) WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS divar_contact_consent_ads (
    grant_id UUID NOT NULL REFERENCES divar_contact_consents(grant_id) ON DELETE CASCADE,
    ad_id TEXT NOT NULL REFERENCES divar_ad_discoveries(ad_id) ON DELETE CASCADE,
    PRIMARY KEY (grant_id,ad_id)
);

CREATE TABLE IF NOT EXISTS divar_ad_contacts (
    contact_id UUID PRIMARY KEY,
    ad_id TEXT NOT NULL REFERENCES divar_ad_discoveries(ad_id) ON DELETE CASCADE,
    phone_normalized TEXT NOT NULL CHECK (phone_normalized ~ '^0(9[0-9]{9}|[1-8][0-9]{8,9})$'),
    phone_kind TEXT NOT NULL CHECK (phone_kind IN ('mobile','landline')),
    CONSTRAINT divar_phone_kind_matches CHECK (
      (phone_kind='mobile' AND phone_normalized ~ '^09[0-9]{9}$')
      OR (phone_kind='landline' AND phone_normalized ~ '^0[1-8][0-9]{8,9}$')
    ),
    consent_grant_id UUID NOT NULL REFERENCES divar_contact_consents(grant_id),
    source_path TEXT NOT NULL CHECK (length(btrim(source_path)) > 0),
    confidence DOUBLE PRECISION NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    observed_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (ad_id,phone_normalized,consent_grant_id)
);
CREATE INDEX IF NOT EXISTS divar_ad_contacts_ad_idx
  ON divar_ad_contacts (ad_id,observed_at DESC);

-- Database-level guard: the consent must cover this exact ad and be active now.
CREATE OR REPLACE FUNCTION enforce_divar_contact_consent()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    consent_row divar_contact_consents%ROWTYPE;
    ad_advertiser TEXT;
BEGIN
    SELECT * INTO consent_row FROM divar_contact_consents WHERE grant_id = NEW.consent_grant_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'consent grant not found';
    END IF;
    IF consent_row.revoked_at IS NOT NULL
       OR consent_row.granted_at > NEW.observed_at
       OR consent_row.granted_at > NOW()
       OR (consent_row.expires_at IS NOT NULL
           AND (consent_row.expires_at <= NEW.observed_at OR consent_row.expires_at <= NOW())) THEN
        RAISE EXCEPTION 'consent grant is not active for observation time';
    END IF;
    IF consent_row.scope = 'ad' THEN
        IF consent_row.ad_id <> NEW.ad_id THEN
            RAISE EXCEPTION 'single-ad consent does not cover this ad';
        END IF;
    ELSE
        SELECT advertiser_id INTO ad_advertiser FROM divar_ad_discoveries WHERE ad_id = NEW.ad_id;
        IF ad_advertiser IS DISTINCT FROM consent_row.advertiser_id THEN
            RAISE EXCEPTION 'advertiser consent does not match discovered ad';
        END IF;
        IF NOT consent_row.include_future_ads AND NOT EXISTS (
            SELECT 1 FROM divar_contact_consent_ads
             WHERE grant_id = consent_row.grant_id AND ad_id = NEW.ad_id
        ) THEN
            RAISE EXCEPTION 'group consent does not include this ad';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS divar_contact_consent_guard ON divar_ad_contacts;
CREATE TRIGGER divar_contact_consent_guard
BEFORE INSERT OR UPDATE ON divar_ad_contacts
FOR EACH ROW EXECUTE FUNCTION enforce_divar_contact_consent();

-- Revocation permanently purges the contact values previously collected under that grant.
CREATE OR REPLACE FUNCTION purge_revoked_divar_contacts()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL THEN
        DELETE FROM divar_ad_contacts WHERE consent_grant_id = NEW.grant_id;
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS divar_consent_revocation_purge ON divar_contact_consents;
CREATE TRIGGER divar_consent_revocation_purge
AFTER UPDATE OF revoked_at ON divar_contact_consents
FOR EACH ROW EXECUTE FUNCTION purge_revoked_divar_contacts();

-- Query surface exposes only currently valid grants.
CREATE OR REPLACE VIEW active_divar_ad_contacts AS
SELECT c.contact_id,c.ad_id,c.phone_normalized,c.phone_kind,c.source_path,c.confidence,c.observed_at
  FROM divar_ad_contacts c
  JOIN divar_contact_consents g ON g.grant_id = c.consent_grant_id
  JOIN divar_ad_discoveries a ON a.ad_id = c.ad_id
 WHERE g.revoked_at IS NULL AND g.granted_at <= NOW()
   AND (g.expires_at IS NULL OR g.expires_at > NOW())
   AND ((g.scope='ad' AND g.ad_id=c.ad_id)
     OR (g.scope='advertiser' AND g.advertiser_id=a.advertiser_id
         AND (g.include_future_ads OR EXISTS (
             SELECT 1 FROM divar_contact_consent_ads x
              WHERE x.grant_id=g.grant_id AND x.ad_id=c.ad_id
         ))));

-- Removing an ad from a group grant purges contacts for that narrowed scope.
CREATE OR REPLACE FUNCTION purge_removed_divar_consent_ad()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM divar_ad_contacts WHERE consent_grant_id=OLD.grant_id AND ad_id=OLD.ad_id;
    RETURN OLD;
END;
$$;
DROP TRIGGER IF EXISTS divar_consent_ad_removal_purge ON divar_contact_consent_ads;
CREATE TRIGGER divar_consent_ad_removal_purge
AFTER DELETE ON divar_contact_consent_ads
FOR EACH ROW EXECUTE FUNCTION purge_removed_divar_consent_ad();

-- Consent evidence is immutable; only expiry shortening and revocation are permitted.
CREATE OR REPLACE FUNCTION protect_divar_consent_evidence()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.grant_id IS DISTINCT FROM OLD.grant_id
       OR NEW.scope IS DISTINCT FROM OLD.scope
       OR NEW.ad_id IS DISTINCT FROM OLD.ad_id
       OR NEW.advertiser_id IS DISTINCT FROM OLD.advertiser_id
       OR NEW.evidence_ref IS DISTINCT FROM OLD.evidence_ref
       OR NEW.granted_at IS DISTINCT FROM OLD.granted_at
       OR NEW.include_future_ads IS DISTINCT FROM OLD.include_future_ads THEN
        RAISE EXCEPTION 'consent evidence fields are immutable';
    END IF;
    IF OLD.expires_at IS DISTINCT FROM NEW.expires_at
       AND (NEW.expires_at IS NULL OR
            (OLD.expires_at IS NOT NULL AND NEW.expires_at > OLD.expires_at)) THEN
        RAISE EXCEPTION 'consent expiry may only be shortened';
    END IF;
    IF OLD.revoked_at IS NOT NULL AND NEW.revoked_at IS DISTINCT FROM OLD.revoked_at THEN
        RAISE EXCEPTION 'revocation cannot be reversed or rewritten';
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS divar_consent_evidence_immutable ON divar_contact_consents;
CREATE TRIGGER divar_consent_evidence_immutable
BEFORE UPDATE ON divar_contact_consents
FOR EACH ROW EXECUTE FUNCTION protect_divar_consent_evidence();

-- Group allowlist entries must refer to the same advertiser and an active group grant.
CREATE OR REPLACE FUNCTION validate_divar_group_consent_ad()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    consent_row divar_contact_consents%ROWTYPE;
    ad_advertiser TEXT;
BEGIN
    SELECT * INTO consent_row FROM divar_contact_consents WHERE grant_id=NEW.grant_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'group consent grant not found';
    END IF;
    IF consent_row.scope <> 'advertiser' OR consent_row.revoked_at IS NOT NULL
       OR consent_row.granted_at > NOW()
       OR (consent_row.expires_at IS NOT NULL AND consent_row.expires_at <= NOW()) THEN
        RAISE EXCEPTION 'group consent grant is not active';
    END IF;
    SELECT advertiser_id INTO ad_advertiser FROM divar_ad_discoveries WHERE ad_id=NEW.ad_id;
    IF ad_advertiser IS DISTINCT FROM consent_row.advertiser_id THEN
        RAISE EXCEPTION 'group consent advertiser does not match ad';
    END IF;
    IF consent_row.include_future_ads THEN
        RAISE EXCEPTION 'future-wide consent does not need explicit allowlist rows';
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS divar_group_consent_ad_guard ON divar_contact_consent_ads;
CREATE TRIGGER divar_group_consent_ad_guard
BEFORE INSERT OR UPDATE ON divar_contact_consent_ads
FOR EACH ROW EXECUTE FUNCTION validate_divar_group_consent_ad();
