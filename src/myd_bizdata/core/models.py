"""مدل‌های مستقل از دیتابیس برای دامنه کسب‌وکار و منشأ داده."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SourceKind(StrEnum):
    OFFICIAL_API = "official_api"
    OFFICIAL_DIRECTORY = "official_directory"
    OPEN_DATA = "open_data"
    WEBSITE = "website"
    MANUAL = "manual"


@dataclass(frozen=True, slots=True)
class FieldProvenance:
    """منشأ مقدار یک فیلد؛ value عمداً در مدل Business نگهداری می‌شود."""

    source_id: str
    observed_at: datetime
    source_record_id: str | None = None
    source_url: str | None = None
    confidence: float | None = None
    license_id: str | None = None

    def __post_init__(self) -> None:
        if not self.source_id.strip():
            raise ValueError("source_id نباید خالی باشد")
        if self.observed_at.tzinfo is None:
            raise ValueError("observed_at باید timezone-aware باشد")
        if self.confidence is not None and not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence باید بین 0 و 1 باشد")


@dataclass(frozen=True, slots=True)
class SourceDefinition:
    source_id: str
    name: str
    kind: SourceKind
    homepage: str | None
    license_id: str
    terms_url: str | None = None
    attribution: str | None = None
    enabled: bool = False
    reviewed_at: datetime | None = None
    notes: str | None = None
    endpoint_url: str | None = None

    def __post_init__(self) -> None:
        if not self.source_id.strip() or not self.name.strip():
            raise ValueError("شناسه و نام منبع الزامی است")
        if not self.license_id.strip():
            raise ValueError("وضعیت مجوز منبع باید صریح باشد")
        if self.reviewed_at is not None and self.reviewed_at.tzinfo is None:
            raise ValueError("reviewed_at باید timezone-aware باشد")
        if self.endpoint_url is not None and not self.endpoint_url.startswith("https://"):
            raise ValueError("endpoint_url منبع باید HTTPS باشد")


@dataclass(frozen=True, slots=True)
class BusinessSource:
    """اتصال یک رکورد کسب‌وکار به رکورد خام یک منبع."""

    business_id: UUID
    source_id: str
    source_record_id: str
    source_url: str | None
    observed_at: datetime
    raw_payload_hash: str | None = None

    def __post_init__(self) -> None:
        if not self.source_id.strip() or not self.source_record_id.strip():
            raise ValueError("source_id و source_record_id الزامی هستند")
        if self.observed_at.tzinfo is None:
            raise ValueError("observed_at باید timezone-aware باشد")


@dataclass(slots=True)
class Business:
    """نمای استاندارد کسب‌وکار؛ بدون وابستگی به ORM یا منبع خاص."""

    name: str
    business_id: UUID = field(default_factory=uuid4)
    legal_name: str | None = None
    category: str | None = None
    description: str | None = None
    phone: str | None = None
    website: str | None = None
    email: str | None = None
    address: str | None = None
    city: str | None = None
    region: str | None = None
    country_code: str | None = None
    postal_code: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    is_active: bool | None = None
    first_seen_at: datetime = field(default_factory=utc_now)
    last_seen_at: datetime = field(default_factory=utc_now)
    provenance: dict[str, FieldProvenance] = field(default_factory=dict)
    attributes: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.business_id, UUID):
            self.business_id = UUID(str(self.business_id))
        for field_name, provenance in self.provenance.items():
            if not isinstance(provenance, FieldProvenance):
                raise TypeError(f"provenance[{field_name}] باید FieldProvenance باشد")
