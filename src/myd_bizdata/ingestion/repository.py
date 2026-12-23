"""PostgreSQL persistence and durable queue for ingestion workers."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from myd_bizdata.core.models import SourceDefinition, SourceKind
from myd_bizdata.sdk.contracts import ExtractedRecord

if TYPE_CHECKING:
    from myd_bizdata.adapters.divar_json import DivarAdSnapshot


class IngestionRepository:
    """Transactional write path, job queue, schedules and operational history."""

    BUSINESS_FIELDS = (
        "name", "legal_name", "category", "description", "phone", "website",
        "email", "address", "city", "region", "country_code", "postal_code",
        "latitude", "longitude", "is_active",
    )

    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = dsn or os.getenv("DATABASE_URL", "")

    def _connect(self):
        if not self.dsn:
            raise RuntimeError("متغیر DATABASE_URL تنظیم نشده است")
        return psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5)

    def list_sources(self) -> list[SourceDefinition]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT source_id,name,kind,homepage,license_id,terms_url,attribution,"
                "enabled,reviewed_at,notes,endpoint_url FROM source_registry ORDER BY source_id"
            ).fetchall()
        return [
            SourceDefinition(
                source_id=row["source_id"], name=row["name"],
                kind=SourceKind(row["kind"]), homepage=row["homepage"],
                license_id=row["license_id"], terms_url=row["terms_url"],
                attribution=row["attribution"], enabled=row["enabled"],
                reviewed_at=row["reviewed_at"], notes=row["notes"], endpoint_url=row["endpoint_url"],
            )
            for row in rows
        ]

    def enqueue(self, source_id: str, *, scheduled_at: datetime | None = None,
                max_attempts: int = 3) -> UUID:
        if max_attempts < 1:
            raise ValueError("max_attempts باید حداقل یک باشد")
        job_id = uuid4()
        with self._connect() as conn:
            source = conn.execute(
                "SELECT enabled,reviewed_at FROM source_registry WHERE source_id=%s",
                [source_id],
            ).fetchone()
            if source is None:
                raise KeyError(f"منبع ثبت نشده است: {source_id}")
            if not source["enabled"] or source["reviewed_at"] is None:
                raise PermissionError(f"منبع {source_id!r} هنوز بازبینی و فعال نشده است")
            conn.execute(
                "INSERT INTO extraction_jobs (job_id,source_id,scheduled_at,max_attempts) "
                "VALUES (%s,%s,%s,%s)",
                [job_id, source_id, scheduled_at or datetime.now(timezone.utc), max_attempts],
            )
        return job_id

    def schedule_source(self, source_id: str, *, interval_seconds: int,
                        enabled: bool = True) -> UUID:
        if interval_seconds < 60:
            raise ValueError("حداقل فاصله زمان‌بندی ۶۰ ثانیه است")
        schedule_id = uuid4()
        with self._connect() as conn:
            source = conn.execute(
                "SELECT enabled,reviewed_at FROM source_registry WHERE source_id=%s",
                [source_id],
            ).fetchone()
            if source is None:
                raise KeyError(f"منبع ثبت نشده است: {source_id}")
            if enabled and (not source["enabled"] or source["reviewed_at"] is None):
                raise PermissionError(f"منبع {source_id!r} هنوز بازبینی و فعال نشده است")
            row = conn.execute(
                """
                INSERT INTO extraction_schedules
                    (schedule_id,source_id,interval_seconds,enabled,next_run_at)
                VALUES (%s,%s,%s,%s,now()+make_interval(secs => %s))
                ON CONFLICT (source_id) DO UPDATE SET
                    interval_seconds=EXCLUDED.interval_seconds,
                    enabled=EXCLUDED.enabled,
                    next_run_at=EXCLUDED.next_run_at,
                    updated_at=now()
                RETURNING schedule_id
                """,
                [schedule_id, source_id, interval_seconds, enabled, interval_seconds],
            ).fetchone()
        return row["schedule_id"]

    def enqueue_due_schedules(self, *, limit: int = 50) -> int:
        if not 1 <= limit <= 500:
            raise ValueError("limit باید بین ۱ تا ۵۰۰ باشد")
        count = 0
        with self._connect() as conn:
            schedules = conn.execute(
                """
                SELECT s.schedule_id,s.source_id FROM extraction_schedules AS s
                JOIN source_registry AS r USING (source_id)
                WHERE s.enabled=TRUE AND s.next_run_at<=now()
                  AND r.enabled=TRUE AND r.reviewed_at IS NOT NULL
                ORDER BY s.next_run_at
                FOR UPDATE OF s SKIP LOCKED LIMIT %s
                """,
                [limit],
            ).fetchall()
            for schedule in schedules:
                conn.execute(
                    "INSERT INTO extraction_jobs (job_id,source_id,schedule_id,scheduled_at) "
                    "VALUES (%s,%s,%s,now())",
                    [uuid4(), schedule["source_id"], schedule["schedule_id"]],
                )
                conn.execute(
                    "UPDATE extraction_schedules SET last_enqueued_at=now(),"
                    "next_run_at=now()+make_interval(secs => interval_seconds),updated_at=now() "
                    "WHERE schedule_id=%s",
                    [schedule["schedule_id"]],
                )
                count += 1
        return count

    def claim_next_job(self, worker_id: str, *, lease_seconds: int = 300) -> dict[str, Any] | None:
        if not worker_id.strip() or lease_seconds < 30:
            raise ValueError("worker_id الزامی و lease حداقل ۳۰ ثانیه است")
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE extraction_jobs SET status='failed',
                    last_error=COALESCE(last_error,'worker lease expired; attempts exhausted'),
                    locked_by=NULL,locked_at=NULL,updated_at=now()
                WHERE status='running' AND locked_at < now()-make_interval(secs => %s)
                  AND attempts >= max_attempts
                """,
                [lease_seconds],
            )
            conn.execute(
                """
                UPDATE extraction_jobs SET status='queued',locked_by=NULL,locked_at=NULL,
                    scheduled_at=now(),updated_at=now()
                WHERE status='running' AND locked_at < now()-make_interval(secs => %s)
                  AND attempts < max_attempts
                """,
                [lease_seconds],
            )
            row = conn.execute(
                """
                WITH candidate AS (
                    SELECT queued.job_id FROM extraction_jobs AS queued
                    JOIN source_registry AS src ON src.source_id=queued.source_id
                    WHERE queued.status='queued' AND queued.scheduled_at<=now()
                      AND queued.attempts<queued.max_attempts
                      AND src.enabled=TRUE AND src.reviewed_at IS NOT NULL
                      AND NOT EXISTS (
                          SELECT 1 FROM extraction_jobs AS active
                          WHERE active.source_id=queued.source_id AND active.status='running'
                      )
                    ORDER BY queued.scheduled_at,queued.created_at
                    FOR UPDATE OF queued,src SKIP LOCKED LIMIT 1
                )
                UPDATE extraction_jobs AS job SET status='running',
                    attempts=job.attempts+1,locked_by=%s,locked_at=now(),updated_at=now()
                FROM candidate WHERE job.job_id=candidate.job_id
                RETURNING job.job_id,job.source_id,job.schedule_id,job.attempts,
                    job.max_attempts,job.locked_at
                """,
                [worker_id],
            ).fetchone()
        return dict(row) if row else None

    def start_run(self, *, run_id: UUID, job_id: UUID, source_id: str,
                  started_at: datetime) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO extraction_runs (run_id,job_id,source_id,status,started_at) "
                "VALUES (%s,%s,%s,'running',%s)",
                [run_id, job_id, source_id, started_at],
            )
            conn.execute(
                "UPDATE extraction_jobs SET run_id=%s,updated_at=now() WHERE job_id=%s",
                [run_id, job_id],
            )

    def persist_records(self, records: tuple[ExtractedRecord, ...]) -> dict[str, int]:
        counts = {"inserted": 0, "updated": 0, "unchanged": 0}
        with self._connect() as conn:
            for record in records:
                business = record.business
                source_record = record.source_record
                existing_link = conn.execute(
                    "SELECT business_id FROM business_sources "
                    "WHERE source_id=%s AND source_record_id=%s FOR UPDATE",
                    [source_record.source_id, source_record.source_record_id],
                ).fetchone()
                business_id = existing_link["business_id"] if existing_link else business.business_id
                current = conn.execute(
                    "SELECT * FROM businesses WHERE business_id=%s FOR UPDATE",
                    [business_id],
                ).fetchone()
                incoming = {field: getattr(business, field) for field in self.BUSINESS_FIELDS}
                incoming["attributes"] = dict(business.attributes or {})
                changed: dict[str, tuple[Any, Any]] = {}

                if current is None:
                    conn.execute(
                        """
                        INSERT INTO businesses (
                            business_id,name,legal_name,category,description,phone,website,email,
                            address,city,region,country_code,postal_code,latitude,longitude,is_active,
                            first_seen_at,last_seen_at,attributes
                        ) VALUES (
                            %(business_id)s,%(name)s,%(legal_name)s,%(category)s,%(description)s,
                            %(phone)s,%(website)s,%(email)s,%(address)s,%(city)s,%(region)s,
                            %(country_code)s,%(postal_code)s,%(latitude)s,%(longitude)s,%(is_active)s,
                            %(first_seen_at)s,%(last_seen_at)s,%(attributes)s
                        )
                        """,
                        {
                            **incoming, "business_id": business_id,
                            "first_seen_at": business.first_seen_at,
                            "last_seen_at": business.last_seen_at,
                            "attributes": Jsonb(incoming["attributes"]),
                        },
                    )
                    changed = {
                        field: (None, value) for field, value in incoming.items()
                        if value is not None and (field != "attributes" or value)
                    }
                    counts["inserted"] += 1
                else:
                    updates: dict[str, Any] = {}
                    for field, value in incoming.items():
                        if field == "attributes":
                            merged = {**(current.get("attributes") or {}), **value}
                            if merged != (current.get("attributes") or {}):
                                updates[field] = Jsonb(merged)
                                changed[field] = (current.get(field) or {}, merged)
                        elif value is not None and current.get(field) != value:
                            updates[field] = value
                            changed[field] = (current.get(field), value)
                    if updates:
                        assignments = ",".join(f"{field}=%s" for field in updates)
                        conn.execute(
                            f"UPDATE businesses SET {assignments},"
                            "first_seen_at=LEAST(first_seen_at,%s),"
                            "last_seen_at=GREATEST(last_seen_at,%s),updated_at=now() "
                            "WHERE business_id=%s",
                            [*updates.values(), business.first_seen_at,
                             business.last_seen_at, business_id],
                        )
                        counts["updated"] += 1
                    else:
                        conn.execute(
                            "UPDATE businesses SET first_seen_at=LEAST(first_seen_at,%s),"
                            "last_seen_at=GREATEST(last_seen_at,%s) WHERE business_id=%s",
                            [business.first_seen_at, business.last_seen_at, business_id],
                        )
                        counts["unchanged"] += 1

                conn.execute(
                    """
                    INSERT INTO business_sources
                        (business_id,source_id,source_record_id,source_url,observed_at,raw_payload_hash)
                    VALUES (%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (source_id,source_record_id) DO UPDATE SET
                        source_url=COALESCE(EXCLUDED.source_url,business_sources.source_url),
                        observed_at=GREATEST(EXCLUDED.observed_at,business_sources.observed_at),
                        raw_payload_hash=COALESCE(EXCLUDED.raw_payload_hash,business_sources.raw_payload_hash)
                    """,
                    [business_id, source_record.source_id, source_record.source_record_id,
                     source_record.source_url, source_record.observed_at,
                     source_record.raw_payload_hash],
                )

                for field_name, (old_value, new_value) in changed.items():
                    conn.execute(
                        """
                        INSERT INTO business_change_history
                            (business_id,field_name,old_value,new_value,source_id,
                             source_record_id,observed_at)
                        VALUES (%s,%s,%s,%s,%s,%s,%s)
                        """,
                        [business_id, field_name, Jsonb(old_value), Jsonb(new_value),
                         source_record.source_id, source_record.source_record_id,
                         source_record.observed_at],
                    )

                for field_name, provenance in business.provenance.items():
                    if provenance.source_id != source_record.source_id:
                        continue
                    conn.execute(
                        """
                        INSERT INTO business_field_provenance
                            (business_id,field_name,source_id,source_record_id,source_url,
                             observed_at,confidence,license_id)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT DO NOTHING
                        """,
                        [business_id, field_name, provenance.source_id,
                         provenance.source_record_id or source_record.source_record_id,
                         provenance.source_url or source_record.source_url,
                         provenance.observed_at, provenance.confidence, provenance.license_id],
                    )
        return counts

    def persist_divar_snapshot(self, snapshot: "DivarAdSnapshot") -> dict[str, int]:
        """Persist a Divar ad snapshot and consent-authorized contacts atomically.

        Ad metadata is retained even when no contact is available. Contact values
        are written only when the parser marks the snapshot as consented and the
        database contains a matching, currently valid consent grant.
        """
        if not snapshot.ad_id or not snapshot.url:
            raise ValueError("شناسه و URL آگهی برای ذخیره‌سازی الزامی هستند")
        if snapshot.contact_status not in {
            "phone_unavailable", "consent_required", "consented_contact", "not_applicable"
        }:
            raise ValueError("وضعیت تماس آگهی نامعتبر است")
        if snapshot.contacts and snapshot.contact_status != "consented_contact":
            raise PermissionError("ذخیره شماره بدون وضعیت رضایت معتبر مجاز نیست")
        if snapshot.contact_status == "consented_contact" and not snapshot.contacts:
            raise ValueError("وضعیت consented_contact بدون شماره معتبر است")

        counts = {"ads_inserted": 0, "ads_updated": 0, "contacts_inserted": 0,
                  "contacts_updated": 0, "contacts_unchanged": 0}
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT ad_id FROM divar_ad_discoveries WHERE ad_id=%s FOR UPDATE",
                [snapshot.ad_id],
            ).fetchone()
            conn.execute(
                """
                INSERT INTO divar_ad_discoveries
                    (ad_id,ad_url,title,advertiser_id,first_seen_at,last_seen_at,
                     payload_sha256,contact_status)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (ad_id) DO UPDATE SET
                    ad_url=EXCLUDED.ad_url,
                    title=COALESCE(EXCLUDED.title,divar_ad_discoveries.title),
                    advertiser_id=COALESCE(EXCLUDED.advertiser_id,divar_ad_discoveries.advertiser_id),
                    first_seen_at=LEAST(divar_ad_discoveries.first_seen_at,EXCLUDED.first_seen_at),
                    last_seen_at=GREATEST(divar_ad_discoveries.last_seen_at,EXCLUDED.last_seen_at),
                    payload_sha256=EXCLUDED.payload_sha256,
                    contact_status=EXCLUDED.contact_status,
                    updated_at=now()
                """,
                [snapshot.ad_id, snapshot.url, snapshot.title, snapshot.advertiser_id,
                 snapshot.captured_at, snapshot.captured_at, snapshot.payload_sha256,
                 snapshot.contact_status],
            )
            counts["ads_updated" if existing else "ads_inserted"] = 1

            if not snapshot.contacts:
                return counts

            grant = conn.execute(
                """
                SELECT g.grant_id
                  FROM divar_contact_consents AS g
                  LEFT JOIN divar_contact_consent_ads AS ga
                    ON ga.grant_id=g.grant_id AND ga.ad_id=%s
                 WHERE g.revoked_at IS NULL
                   AND g.granted_at <= %s AND g.granted_at <= now()
                   AND (g.expires_at IS NULL OR
                        (g.expires_at > %s AND g.expires_at > now()))
                   AND (
                       (g.scope='ad' AND g.ad_id=%s)
                       OR
                       (g.scope='advertiser'
                        AND g.advertiser_id=%s
                        AND (g.include_future_ads=TRUE OR ga.ad_id IS NOT NULL))
                   )
                 ORDER BY CASE WHEN g.scope='ad' THEN 0 ELSE 1 END,
                          g.granted_at DESC
                 LIMIT 1
                 FOR SHARE OF g
                """,
                [snapshot.ad_id, snapshot.captured_at, snapshot.captured_at,
                 snapshot.ad_id, snapshot.advertiser_id],
            ).fetchone()
            if grant is None:
                raise PermissionError(
                    "شماره در Parser تأیید شده، اما مجوز معتبر متناظر در پایگاه داده وجود ندارد"
                )

            for contact in snapshot.contacts:
                result = conn.execute(
                    """
                    INSERT INTO divar_ad_contacts
                        (contact_id,ad_id,phone_normalized,phone_kind,consent_grant_id,
                         source_path,confidence,observed_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (ad_id,phone_normalized) DO UPDATE SET
                        consent_grant_id=EXCLUDED.consent_grant_id,
                        source_path=EXCLUDED.source_path,
                        confidence=GREATEST(divar_ad_contacts.confidence,EXCLUDED.confidence),
                        observed_at=GREATEST(divar_ad_contacts.observed_at,EXCLUDED.observed_at)
                    RETURNING (xmax = 0) AS inserted
                    """,
                    [uuid4(), snapshot.ad_id, contact.value, contact.kind, grant["grant_id"],
                     contact.source_path, contact.confidence, snapshot.captured_at],
                ).fetchone()
                counts["contacts_inserted" if result["inserted"] else "contacts_updated"] += 1
        return counts

    def finish_run(self, *, run_id: UUID, attempts: int, records_seen: int,
                   counts: dict[str, int], started_at: datetime, finished_at: datetime) -> None:
        duration = max(0.0, (finished_at - started_at).total_seconds())
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE extraction_runs SET status='succeeded',finished_at=%s,attempts=%s,
                    records_seen=%s,records_inserted=%s,records_updated=%s,
                    records_unchanged=%s,duration_seconds=%s WHERE run_id=%s
                """,
                [finished_at, attempts, records_seen, counts["inserted"], counts["updated"],
                 counts["unchanged"], duration, run_id],
            )

    def fail_run(self, *, run_id: UUID, error: Exception, started_at: datetime,
                 finished_at: datetime, attempts: int = 0) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE extraction_runs SET status='failed',finished_at=%s,attempts=%s,
                    error_type=%s,error_message=%s,duration_seconds=%s WHERE run_id=%s
                """,
                [finished_at, attempts, type(error).__name__, str(error)[:2000],
                 max(0.0, (finished_at-started_at).total_seconds()), run_id],
            )

    def complete_job(self, job_id: UUID) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE extraction_jobs SET status='succeeded',locked_by=NULL,locked_at=NULL,"
                "last_error=NULL,updated_at=now() WHERE job_id=%s",
                [job_id],
            )

    def fail_job(self, job_id: UUID, error: Exception, *, retry_delay_seconds: int = 60) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT attempts,max_attempts FROM extraction_jobs WHERE job_id=%s FOR UPDATE",
                [job_id],
            ).fetchone()
            if row is None:
                return False
            retry = row["attempts"] < row["max_attempts"]
            conn.execute(
                """
                UPDATE extraction_jobs SET status=%s,scheduled_at=%s,locked_by=NULL,
                    locked_at=NULL,last_error=%s,updated_at=now() WHERE job_id=%s
                """,
                ["queued" if retry else "failed",
                 datetime.now(timezone.utc)+timedelta(seconds=retry_delay_seconds),
                 f"{type(error).__name__}: {error}"[:2000], job_id],
            )
        return retry

    def update_source_health(self, *, source_id: str, run_id: UUID, status: str,
                             started_at: datetime, finished_at: datetime,
                             records_seen: int = 0, error: Exception | None = None) -> None:
        duration = max(0.0, (finished_at-started_at).total_seconds())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO source_health (
                    source_id,last_run_id,last_status,consecutive_failures,last_started_at,
                    last_finished_at,last_success_at,last_failure_at,last_error,
                    last_duration_seconds,last_records_seen,updated_at
                ) VALUES (
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now()
                )
                ON CONFLICT (source_id) DO UPDATE SET
                    last_run_id=EXCLUDED.last_run_id,last_status=EXCLUDED.last_status,
                    consecutive_failures=CASE WHEN EXCLUDED.last_status='succeeded'
                        THEN 0 ELSE source_health.consecutive_failures+1 END,
                    last_started_at=EXCLUDED.last_started_at,
                    last_finished_at=EXCLUDED.last_finished_at,
                    last_success_at=CASE WHEN EXCLUDED.last_status='succeeded'
                        THEN EXCLUDED.last_finished_at ELSE source_health.last_success_at END,
                    last_failure_at=CASE WHEN EXCLUDED.last_status='failed'
                        THEN EXCLUDED.last_finished_at ELSE source_health.last_failure_at END,
                    last_error=EXCLUDED.last_error,
                    last_duration_seconds=EXCLUDED.last_duration_seconds,
                    last_records_seen=EXCLUDED.last_records_seen,updated_at=now()
                """,
                [source_id, run_id, status, 0 if status == "succeeded" else 1,
                 started_at, finished_at,
                 finished_at if status == "succeeded" else None,
                 finished_at if status == "failed" else None,
                 str(error)[:2000] if error else None, duration, records_seen],
            )

    def operational_status(self, *, limit: int = 50) -> dict[str, Any]:
        with self._connect() as conn:
            sources = conn.execute(
                """
                SELECT r.source_id,r.name,r.enabled,r.reviewed_at,h.last_status,
                    h.consecutive_failures,h.last_started_at,h.last_finished_at,
                    h.last_success_at,h.last_error,h.last_duration_seconds,h.last_records_seen
                FROM source_registry r LEFT JOIN source_health h USING (source_id)
                ORDER BY r.source_id
                """
            ).fetchall()
            runs = conn.execute(
                """
                SELECT run_id,job_id,source_id,status,started_at,finished_at,attempts,
                    records_seen,records_inserted,records_updated,records_unchanged,
                    error_type,error_message,duration_seconds
                FROM extraction_runs ORDER BY started_at DESC LIMIT %s
                """,
                [limit],
            ).fetchall()
            jobs = conn.execute(
                """
                SELECT status,count(*) AS count FROM extraction_jobs GROUP BY status
                """
            ).fetchall()
        return {
            "sources": [dict(row) for row in sources],
            "recent_runs": [dict(row) for row in runs],
            "jobs": {row["status"]: int(row["count"]) for row in jobs},
        }

    def fail_job_permanently(self, job_id: UUID, error: Exception) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE extraction_jobs SET status='failed',locked_by=NULL,locked_at=NULL,"
                "last_error=%s,updated_at=now() WHERE job_id=%s",
                [f"{type(error).__name__}: {error}"[:2000], job_id],
            )

    def register_source(self, source: SourceDefinition) -> None:
        """Register metadata conservatively; new sources stay disabled until reviewed."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO source_registry
                    (source_id,name,kind,homepage,license_id,terms_url,attribution,
                     enabled,reviewed_at,notes,endpoint_url)
                VALUES (%s,%s,%s,%s,%s,%s,%s,FALSE,NULL,%s,%s)
                ON CONFLICT (source_id) DO NOTHING
                """,
                [source.source_id, source.name, source.kind.value, source.homepage,
                 source.license_id, source.terms_url, source.attribution, source.notes, source.endpoint_url],
            )
            current = conn.execute(
                "SELECT license_id,terms_url,endpoint_url FROM source_registry WHERE source_id=%s",
                [source.source_id],
            ).fetchone()
            if (current["license_id"] != source.license_id
                    or current["terms_url"] != source.terms_url
                    or current["endpoint_url"] != source.endpoint_url):
                raise ValueError(
                    "مجوز، URL شرایط یا endpoint منبع با ثبت قبلی متفاوت است؛ تغییر آن نیازمند بازبینی صریح است"
                )
