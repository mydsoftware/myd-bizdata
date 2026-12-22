"""اجرای کنترل‌شده Adapterها با review gate، rate limit و retry."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from uuid import UUID

from myd_bizdata.core.models import BusinessSource
from myd_bizdata.core.registry import SourceRegistry
from myd_bizdata.core.validation import validate_business

from .contracts import ExtractionContext, ExtractionReport, ExtractedRecord, Extractor
from .errors import (
    AdapterContractError,
    ExtractionFailed,
    PermanentExtractionError,
    SourceNotApprovedError,
)
from .policy import AsyncRateLimiter, RetryPolicy


class ExtractionRunner:
    def __init__(
        self,
        registry: SourceRegistry,
        retry_policy: RetryPolicy | None = None,
        min_interval_seconds: float = 1.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.registry = registry
        self.retry_policy = retry_policy or RetryPolicy()
        self.min_interval_seconds = min_interval_seconds
        self._sleep = sleep
        self._limiters: dict[str, AsyncRateLimiter] = {}

    def _limiter_for(self, source_id: str) -> AsyncRateLimiter:
        if source_id not in self._limiters:
            self._limiters[source_id] = AsyncRateLimiter(self.min_interval_seconds)
        return self._limiters[source_id]

    async def run(self, adapter: Extractor, *, run_id: UUID | None = None) -> ExtractionReport:
        source_id = adapter.source_id
        try:
            source = self.registry.get(source_id)
        except KeyError as exc:
            raise SourceNotApprovedError(str(exc)) from exc

        if not self.registry.is_usable(source_id):
            raise SourceNotApprovedError(
                f"منبع {source_id!r} فعال و دارای review ثبت‌شده نیست"
            )

        context_kwargs = {"source": source, "rate_limiter": self._limiter_for(source_id)}
        if run_id is not None:
            context_kwargs["run_id"] = run_id
        context = ExtractionContext(**context_kwargs)
        started_at = datetime.now(timezone.utc)

        for attempt in range(1, self.retry_policy.max_attempts + 1):
            try:
                records = tuple(await adapter.extract(context))
                self._validate_records(source_id, records)
                return ExtractionReport(
                    source_id=source_id,
                    run_id=context.run_id,
                    records=records,
                    attempts=attempt,
                    started_at=started_at,
                    finished_at=datetime.now(timezone.utc),
                )
            except Exception as exc:
                if not self.retry_policy.should_retry(exc, attempt):
                    if isinstance(exc, (AdapterContractError, PermanentExtractionError, SourceNotApprovedError)):
                        raise
                    raise ExtractionFailed(source_id, attempt, exc) from exc
                await self._sleep(self.retry_policy.delay_for(attempt))

        raise ExtractionFailed(source_id, self.retry_policy.max_attempts, RuntimeError("unknown"))

    @staticmethod
    def _validate_records(source_id: str, records: tuple) -> None:
        for index, record in enumerate(records):
            if not isinstance(record, ExtractedRecord):
                raise AdapterContractError(f"رکورد شماره {index} از نوع ExtractedRecord نیست")
            source_record: BusinessSource = record.source_record
            if source_record.source_id != source_id:
                raise AdapterContractError(
                    f"source_id رکورد {index} با Adapter برابر نیست"
                )
            issues = validate_business(record.business)
            if issues:
                summary = ", ".join(f"{item.field}:{item.code}" for item in issues)
                raise AdapterContractError(f"Business نامعتبر در رکورد {index}: {summary}")
            for field_name, provenance in record.business.provenance.items():
                if provenance.source_id != source_id:
                    raise AdapterContractError(
                        f"منشأ فیلد {field_name!r} در رکورد {index} با Adapter برابر نیست"
                    )
