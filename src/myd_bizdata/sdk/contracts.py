"""قراردادهای عمومی و مستقل از فناوری برای Adapterها."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol
from uuid import UUID, uuid4

from myd_bizdata.core.models import Business, BusinessSource, SourceDefinition


class RequestRateLimiter(Protocol):
    async def acquire(self) -> None: ...


@dataclass(frozen=True, slots=True)
class ExtractionContext:
    source: SourceDefinition
    run_id: UUID = field(default_factory=uuid4)
    requested_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: Mapping[str, object] = field(default_factory=dict)
    rate_limiter: RequestRateLimiter | None = None

    def __post_init__(self) -> None:
        if self.requested_at.tzinfo is None:
            raise ValueError("requested_at باید timezone-aware باشد")


@dataclass(frozen=True, slots=True)
class ExtractedRecord:
    business: Business
    source_record: BusinessSource

    def __post_init__(self) -> None:
        if self.business.business_id != self.source_record.business_id:
            raise ValueError("business_id در Business و BusinessSource باید یکسان باشد")


@dataclass(frozen=True, slots=True)
class ExtractionReport:
    source_id: str
    run_id: UUID
    records: tuple[ExtractedRecord, ...]
    attempts: int
    started_at: datetime
    finished_at: datetime

    @property
    def record_count(self) -> int:
        return len(self.records)

    @property
    def duration_seconds(self) -> float:
        return max(0.0, (self.finished_at - self.started_at).total_seconds())


class Extractor(Protocol):
    """قرارداد structural؛ Adapter به کلاس پایه اجباری وابسته نیست."""

    @property
    def source_id(self) -> str: ...

    async def extract(self, context: ExtractionContext) -> Sequence[ExtractedRecord]: ...


