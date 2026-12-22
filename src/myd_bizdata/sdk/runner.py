"""اجرای کنترل‌شده Adapterها با review gate، rate limit و retry."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from time import monotonic

from myd_bizdata.core.models import BusinessSource
from myd_bizdata.core.registry import SourceRegistry
from myd_bizdata.core.validation import validate_business

from .contracts import ExtractionContext, ExtractionReport, Extractor
from .errors import (
    AdapterContractError,
    ExtractionFailed,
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

    async def run(self, adapter: Extractor) -> ExtractionReport:
        source_id = adapter.source_id
        try:
            source = self.registry.get(source_id)
        except KeyError as exc:
            raise SourceNotApprovedError(str(exc)) from exc

        if not self.registry.is_usable(source_id):
            raise SourceNotApprovedError(
                f"منبع {source_id!r} فعال و دارای review ثبت‌شده نیست"
            )

        context = ExtractionContext(source=source)
        started_at = datetime.now(timezone.utc)
        started_clock = monotonic()

        for attempt in range(1, self.retry_policy.max_attempts + 1):
            try:
                await self._limiter_for(source_id).acquire()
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
                    if isinstance(exc, (AdapterContractError, SourceNotApprovedError)):
                        raise
                    raise ExtractionFailed(source_id, attempt, exc) from exc
                await self._sleep(self.retry_policy.delay_for(attempt))

        # حلقه فقط با return یا raise خارج می‌شود؛ این مسیر دفاعی است.
        raise ExtractionFailed(source_id, self.retry_policy.max_attempts, RuntimeError("unknown"))

    @staticmethod
    def _validate_records(source_id: str, records: tuple) -> None:
        for index, record in enumerate(records):
            if not hasattr(record, "business") or not hasattr(record, "source_record"):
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
