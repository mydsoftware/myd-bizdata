import unittest
from datetime import datetime, timezone
from uuid import uuid4

from myd_bizdata.core.models import (
    Business, BusinessSource, SourceDefinition, SourceKind,
)
from myd_bizdata.ingestion.worker import IngestionWorker
from myd_bizdata.sdk import RetryPolicy, RetryableExtractionError


NOW = datetime.now(timezone.utc)


def source(*, enabled=True, reviewed_at=NOW):
    return SourceDefinition(
        source_id="worker.test", name="Worker Test", kind=SourceKind.MANUAL,
        homepage=None, license_id="test-license", enabled=enabled,
        reviewed_at=reviewed_at,
    )


class FakeRepository:
    def __init__(self, source_definition=None):
        self.source_definition = source_definition or source()
        self.job = {
            "job_id": uuid4(), "source_id": self.source_definition.source_id,
            "attempts": 1, "max_attempts": 3,
        }
        self.claimed = False
        self.events = []

    def list_sources(self):
        return [self.source_definition]

    def enqueue_due_schedules(self):
        self.events.append("schedules")
        return 0

    def claim_next_job(self, worker_id, lease_seconds=300):
        if self.claimed:
            return None
        self.claimed = True
        self.events.append("claimed")
        return self.job

    def start_run(self, **kwargs):
        self.events.append(("start", kwargs["run_id"]))

    def persist_records(self, records):
        self.events.append(("persist", len(records)))
        return {"inserted": len(records), "updated": 0, "unchanged": 0}

    def finish_run(self, **kwargs):
        self.events.append(("finish", kwargs["run_id"]))

    def complete_job(self, job_id):
        self.events.append(("complete", job_id))

    def fail_run(self, **kwargs):
        self.events.append(("fail_run", kwargs["run_id"]))

    def fail_job(self, job_id, error, retry_delay_seconds=60):
        self.events.append(("retry", job_id))
        return True

    def fail_job_permanently(self, job_id, error):
        self.events.append(("permanent", job_id))

    def update_source_health(self, **kwargs):
        self.events.append(("health", kwargs["status"]))


class DemoAdapter:
    source_id = "worker.test"

    async def extract(self, context):
        business = Business(name="کسب‌وکار آزمایشی")
        source_record = BusinessSource(
            business_id=business.business_id, source_id=self.source_id,
            source_record_id="demo/1", source_url=None, observed_at=NOW,
        )
        return [__import__(
            "myd_bizdata.sdk", fromlist=["ExtractedRecord"]
        ).ExtractedRecord(business, source_record)]


class PermanentFailureAdapter:
    source_id = "worker.test"

    async def extract(self, context):
        from myd_bizdata.sdk import PermanentExtractionError
        raise PermanentExtractionError("policy blocked")


class InvalidConfigAdapter:
    source_id = "worker.test"

    async def extract(self, context):
        raise ValueError("invalid adapter configuration")


class TemporaryFailureAdapter:
    source_id = "worker.test"

    async def extract(self, context):
        raise RetryableExtractionError("temporary network issue")


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_successful_job_persists_records_and_completes(self):
        repository = FakeRepository()
        worker = IngestionWorker(repository, {DemoAdapter.source_id: DemoAdapter()},
                                 worker_id="test-worker", min_interval_seconds=0)
        self.assertTrue(await worker.run_once())
        self.assertIn(("persist", 1), repository.events)
        self.assertTrue(any(event[0] == "complete" for event in repository.events))
        self.assertIn(("health", "succeeded"), repository.events)

    async def test_permanent_failure_is_not_requeued(self):
        repository = FakeRepository()
        worker = IngestionWorker(repository, {PermanentFailureAdapter.source_id: PermanentFailureAdapter()},
                                 worker_id="test-worker", min_interval_seconds=0)
        self.assertTrue(await worker.run_once())
        self.assertTrue(any(event[0] == "permanent" for event in repository.events))
        self.assertIn(("health", "failed"), repository.events)

    async def test_non_retryable_adapter_error_is_not_requeued(self):
        repository = FakeRepository()
        worker = IngestionWorker(repository, {InvalidConfigAdapter.source_id: InvalidConfigAdapter()},
                                 worker_id="test-worker", min_interval_seconds=0)
        self.assertTrue(await worker.run_once())
        self.assertTrue(any(event[0] == "permanent" for event in repository.events))

    async def test_retryable_extraction_failure_requeues_job(self):
        repository = FakeRepository()
        worker = IngestionWorker(repository, {TemporaryFailureAdapter.source_id: TemporaryFailureAdapter()},
                                 worker_id="test-worker", min_interval_seconds=0)
        worker.runner.retry_policy = RetryPolicy(
            max_attempts=1, base_delay_seconds=0, max_delay_seconds=0
        )
        self.assertTrue(await worker.run_once())
        self.assertTrue(any(event[0] == "retry" for event in repository.events))

    async def test_missing_adapter_fails_closed(self):
        repository = FakeRepository()
        worker = IngestionWorker(repository, {}, worker_id="test-worker")
        self.assertTrue(await worker.run_once())
        self.assertTrue(any(event[0] == "permanent" for event in repository.events))

    async def test_idle_worker_returns_false(self):
        repository = FakeRepository()
        repository.claimed = True
        worker = IngestionWorker(repository, {}, worker_id="test-worker")
        self.assertFalse(await worker.run_once())


if __name__ == "__main__":
    unittest.main()
