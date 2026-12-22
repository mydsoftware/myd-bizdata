"""Worker orchestration: approved source -> SDK -> transactional PostgreSQL."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Mapping
from uuid import uuid4

from myd_bizdata.core.registry import SourceRegistry
from myd_bizdata.sdk import (
    AdapterContractError, ExtractionFailed, ExtractionRunner, PermanentExtractionError,
    RetryableExtractionError, SourceNotApprovedError,
)

from .repository import IngestionRepository


class IngestionWorker:
    def __init__(
        self,
        repository: IngestionRepository,
        adapters: Mapping[str, object],
        *,
        worker_id: str,
        min_interval_seconds: float = 1.0,
        lease_seconds: int = 300,
    ) -> None:
        if not worker_id.strip():
            raise ValueError("worker_id الزامی است")
        self.repository = repository
        self.adapters = dict(adapters)
        self.worker_id = worker_id
        self.lease_seconds = lease_seconds
        self.runner = ExtractionRunner(
            SourceRegistry(repository.list_sources()),
            min_interval_seconds=min_interval_seconds,
        )

    async def run_once(self) -> bool:
        self.repository.enqueue_due_schedules()
        job = self.repository.claim_next_job(
            self.worker_id, lease_seconds=self.lease_seconds
        )
        if job is None:
            return False

        # Refresh approval state for every claimed job so revocation takes effect
        # without requiring the long-running worker process to restart.
        self.runner.registry = SourceRegistry(self.repository.list_sources())
        source_id = job["source_id"]
        adapter = self.adapters.get(source_id)
        run_id = uuid4()
        started_at = datetime.now(timezone.utc)
        self.repository.start_run(
            run_id=run_id, job_id=job["job_id"], source_id=source_id,
            started_at=started_at,
        )

        try:
            if adapter is None:
                raise PermanentExtractionError(
                    f"برای منبع {source_id!r} در این Worker هیچ Adapter ثبت نشده است"
                )
            if getattr(adapter, "source_id", None) != source_id:
                raise PermanentExtractionError(
                    "شناسه Adapter با شناسه منبع Job یکسان نیست"
                )
            source = self.runner.registry.get(source_id)
            adapter_endpoint = getattr(adapter, "endpoint", None)
            if adapter_endpoint is not None and source.endpoint_url != adapter_endpoint:
                raise PermanentExtractionError(
                    "endpoint تنظیم‌شده با endpoint ثبت‌شده و بازبینی‌شده منبع یکسان نیست"
                )
            report = await self.runner.run(adapter, run_id=run_id)
            counts = self.repository.persist_records(report.records)
            finished_at = datetime.now(timezone.utc)
            self.repository.finish_run(
                run_id=run_id, attempts=report.attempts,
                records_seen=report.record_count, counts=counts,
                started_at=started_at, finished_at=finished_at,
            )
            self.repository.complete_job(job["job_id"])
            self.repository.update_source_health(
                source_id=source_id, run_id=run_id, status="succeeded",
                started_at=started_at, finished_at=finished_at,
                records_seen=report.record_count,
            )
        except Exception as exc:
            finished_at = datetime.now(timezone.utc)
            attempts = getattr(exc, "attempts", job["attempts"])
            self.repository.fail_run(
                run_id=run_id, error=exc, started_at=started_at,
                finished_at=finished_at, attempts=attempts,
            )
            permanent = isinstance(
                exc, (PermanentExtractionError, AdapterContractError, SourceNotApprovedError)
            ) or (
                isinstance(exc, ExtractionFailed)
                and not isinstance(exc.cause, RetryableExtractionError)
            )
            retry_delay = min(900, 15 * (2 ** max(0, job["attempts"] - 1)))
            if permanent:
                retry_delay = 0
                # A permanent failure must not be retried as a whole job.
                self.repository.fail_job_permanently(job["job_id"], exc)
            else:
                self.repository.fail_job(
                    job["job_id"], exc, retry_delay_seconds=retry_delay
                )
            self.repository.update_source_health(
                source_id=source_id, run_id=run_id, status="failed",
                started_at=started_at, finished_at=finished_at, error=exc,
            )
        return True

    async def run_forever(self, *, poll_interval_seconds: float = 5.0) -> None:
        if poll_interval_seconds < 0.5:
            raise ValueError("فاصله polling نباید کمتر از نیم ثانیه باشد")
        while True:
            processed = await self.run_once()
            if not processed:
                await asyncio.sleep(poll_interval_seconds)
