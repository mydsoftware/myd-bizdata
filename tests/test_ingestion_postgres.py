"""PostgreSQL integration coverage for durable ingestion and queue semantics."""
import os
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import psycopg

from myd_bizdata.core.models import (
    Business, BusinessSource, FieldProvenance, SourceDefinition, SourceKind,
)
from myd_bizdata.ingestion.repository import IngestionRepository
from myd_bizdata.sdk.contracts import ExtractedRecord


@unittest.skipUnless(os.getenv("DATABASE_URL"), "DATABASE_URL is not configured")
class IngestionPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source_id = "phase5.integration"
        cls.repository = IngestionRepository(os.environ["DATABASE_URL"])
        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            conn.execute(
                "INSERT INTO source_registry (source_id,name,kind,license_id,enabled,reviewed_at) "
                "VALUES (%s,%s,%s,%s,true,now()) ON CONFLICT (source_id) DO UPDATE "
                "SET enabled=true,reviewed_at=now()",
                [cls.source_id, "Phase 5 Integration", "manual", "test-license"],
            )

    @classmethod
    def tearDownClass(cls):
        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            conn.execute(
                "DELETE FROM businesses WHERE business_id IN "
                "(SELECT business_id FROM business_sources WHERE source_id=%s)",
                [cls.source_id],
            )
            conn.execute("DELETE FROM extraction_jobs WHERE source_id=%s", [cls.source_id])
            conn.execute("DELETE FROM extraction_schedules WHERE source_id=%s", [cls.source_id])
            conn.execute("DELETE FROM source_health WHERE source_id=%s", [cls.source_id])
            conn.execute("DELETE FROM extraction_runs WHERE source_id=%s", [cls.source_id])
            conn.execute("DELETE FROM business_change_history WHERE source_id=%s", [cls.source_id])
            conn.execute("DELETE FROM business_field_provenance WHERE source_id=%s", [cls.source_id])
            conn.execute("DELETE FROM business_sources WHERE source_id=%s", [cls.source_id])
            conn.execute("DELETE FROM source_registry WHERE source_id=%s", [cls.source_id])

    def record(self, *, name="فروشگاه آزمایشی", source_record_id=None, business_id=None,
               observed_at=None):
        observed_at = observed_at or datetime.now(timezone.utc)
        business = Business(
            name=name, business_id=business_id or uuid4(), city="دزفول",
            first_seen_at=observed_at, last_seen_at=observed_at,
            provenance={
                "name": FieldProvenance(
                    source_id=self.source_id, observed_at=observed_at,
                    source_record_id=source_record_id or "osm/node/phase5",
                    source_url="https://example.test/1", confidence=1.0,
                    license_id="test-license",
                )
            },
        )
        link = BusinessSource(
            business_id=business.business_id, source_id=self.source_id,
            source_record_id=source_record_id or "osm/node/phase5",
            source_url="https://example.test/1", observed_at=observed_at,
            raw_payload_hash="b" * 64,
        )
        return ExtractedRecord(business, link)

    def test_upsert_is_idempotent_and_tracks_real_changes(self):
        first = self.record()
        counts = self.repository.persist_records((first,))
        self.assertEqual(counts["inserted"], 1)

        later = datetime.now(timezone.utc) + timedelta(seconds=2)
        second = self.record(name="فروشگاه به‌روزشده",
                             source_record_id=first.source_record.source_record_id,
                             business_id=uuid4(), observed_at=later)
        counts = self.repository.persist_records((second,))
        self.assertEqual(counts["updated"], 1)

        third = self.record(name="فروشگاه به‌روزشده",
                            source_record_id=first.source_record.source_record_id,
                            business_id=uuid4(), observed_at=later + timedelta(seconds=2))
        counts = self.repository.persist_records((third,))
        self.assertEqual(counts["unchanged"], 1)

        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            rows = conn.execute(
                "SELECT business_id,name FROM businesses b JOIN business_sources s USING (business_id) "
                "WHERE s.source_id=%s AND s.source_record_id=%s",
                [self.source_id, first.source_record.source_record_id],
            ).fetchall()
            history = conn.execute(
                "SELECT field_name,old_value,new_value FROM business_change_history "
                "WHERE source_id=%s AND source_record_id=%s AND field_name='name'",
                [self.source_id, first.source_record.source_record_id],
            ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "فروشگاه به‌روزشده")
        self.assertGreaterEqual(len(history), 2)
        self.assertEqual(rows[0][0], first.business.business_id)

    def test_source_registration_is_disabled_and_endpoint_pinned(self):
        source_id = self.source_id + ".endpoint-check"
        definition = SourceDefinition(
            source_id=source_id, name="Endpoint Check", kind=SourceKind.OPEN_DATA,
            homepage="https://example.test", license_id="ODbL-1.0",
            terms_url="https://provider.test/terms",
            endpoint_url="https://provider.test/api/interpreter",
        )
        self.repository.register_source(definition)
        stored = next(x for x in self.repository.list_sources() if x.source_id == source_id)
        self.assertFalse(stored.enabled)
        self.assertIsNone(stored.reviewed_at)
        self.assertEqual(stored.endpoint_url, definition.endpoint_url)
        with self.assertRaises(PermissionError):
            self.repository.enqueue(source_id)
        with self.assertRaises(PermissionError):
            self.repository.schedule_source(source_id, interval_seconds=3600)
        with self.assertRaises(ValueError):
            self.repository.register_source(
                replace(definition, endpoint_url="https://other.test/api")
            )
        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            conn.execute("DELETE FROM source_registry WHERE source_id=%s", [source_id])

    def test_queue_claim_is_exclusive_and_schedule_enqueues_once(self):
        job_id = self.repository.enqueue(self.source_id)
        second_job_id = self.repository.enqueue(self.source_id)
        claimed = self.repository.claim_next_job("worker-a")
        self.assertEqual(claimed["job_id"], job_id)
        self.assertIsNone(self.repository.claim_next_job("worker-b"))
        self.repository.complete_job(job_id)
        second_claim = self.repository.claim_next_job("worker-b")
        self.assertEqual(second_claim["job_id"], second_job_id)
        self.repository.complete_job(second_job_id)

        schedule_id = self.repository.schedule_source(
            self.source_id, interval_seconds=60, enabled=True
        )
        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            conn.execute(
                "UPDATE extraction_schedules SET next_run_at=now()-interval '1 minute' "
                "WHERE schedule_id=%s", [schedule_id],
            )
        self.assertEqual(self.repository.enqueue_due_schedules(), 1)
        self.assertEqual(self.repository.enqueue_due_schedules(), 0)
        scheduled = self.repository.claim_next_job("worker-c")
        self.assertEqual(scheduled["schedule_id"], schedule_id)
        self.repository.complete_job(scheduled["job_id"])


if __name__ == "__main__":
    unittest.main()
