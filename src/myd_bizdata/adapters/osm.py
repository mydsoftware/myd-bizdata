"""Adapter محدود و قابل‌پیکربندی برای داده‌های POI از OpenStreetMap.

این Adapter به‌صورت پیش‌فرض هیچ endpoint عمومی را انتخاب نمی‌کند؛
endpoint و سیاست بهره‌برداری آن باید توسط اپراتور بررسی و تأیید شوند.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from myd_bizdata.core.models import (
    Business,
    BusinessSource,
    FieldProvenance,
    SourceDefinition,
    SourceKind,
)
from myd_bizdata.core.normalization import normalize_business
from myd_bizdata.sdk.contracts import ExtractionContext, ExtractedRecord
from myd_bizdata.sdk.errors import PermanentExtractionError, RetryableExtractionError

SOURCE_ID = "openstreetmap.overpass"
LICENSE_ID = "ODbL-1.0"
_DEFAULT_TAGS = ("shop", "amenity", "office", "craft", "tourism", "healthcare")


def build_osm_source(
    *,
    endpoint: str,
    endpoint_policy_url: str,
    reviewed_at: datetime | None = None,
    enabled: bool = False,
) -> SourceDefinition:
    """تعریف منبع؛ تا زمان بررسی سیاست endpoint غیرفعال می‌ماند."""
    _validate_endpoint(endpoint)
    if not endpoint_policy_url.startswith("https://"):
        raise ValueError("لینک سیاست endpoint باید HTTPS باشد")
    if reviewed_at is not None and reviewed_at.tzinfo is None:
        raise ValueError("reviewed_at باید timezone-aware باشد")
    return SourceDefinition(
        source_id=SOURCE_ID,
        name="OpenStreetMap via configured Overpass provider",
        kind=SourceKind.OPEN_DATA,
        homepage="https://www.openstreetmap.org/",
        license_id=LICENSE_ID,
        terms_url=endpoint_policy_url,
        attribution="© OpenStreetMap contributors — data available under ODbL",
        enabled=enabled,
        reviewed_at=reviewed_at,
        notes=(
            "ODbL applies to OSM data. Review the selected Overpass operator's "
            "terms separately. Commercial workloads must use a provider that "
            "explicitly permits them or a self-hosted instance."
        ),
        endpoint_url=endpoint,
    )


def _validate_endpoint(endpoint: str) -> None:
    parsed = urlparse(endpoint)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError("Overpass endpoint باید URL معتبر HTTPS و بدون credential باشد")


class OpenStreetMapAdapter:
    """استخراج یک محدوده محدود از عناصر دارای تگ کسب‌وکار در OSM."""

    source_id = SOURCE_ID

    def __init__(
        self,
        *,
        endpoint: str,
        south: float,
        west: float,
        north: float,
        east: float,
        city: str,
        country_code: str = "IR",
        timeout_seconds: int = 45,
        max_elements: int = 5_000,
        user_agent: str = "MYD-BizData/0.1 (+https://github.com/mydsoftware/myd-bizdata)",
        tags: tuple[str, ...] = _DEFAULT_TAGS,
    ) -> None:
        _validate_endpoint(endpoint)
        if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
            raise ValueError("محدوده bbox نامعتبر است")
        if north - south > 1.0 or east - west > 1.0:
            raise ValueError("bbox بزرگ‌تر از یک درجه مجاز نیست؛ محدوده را کوچک‌تر کنید")
        if not city.strip():
            raise ValueError("نام شهر الزامی است")
        if timeout_seconds < 1 or max_elements < 1:
            raise ValueError("timeout و max_elements باید مثبت باشند")
        if not user_agent.strip() or "MYD-BizData" not in user_agent:
            raise ValueError("User-Agent باید هویت MYD-BizData را مشخص کند")
        if not tags or any(tag not in _DEFAULT_TAGS for tag in tags):
            raise ValueError("فقط کلیدهای از پیش تعریف‌شده OSM قابل درخواست هستند")

        self.endpoint = endpoint
        self.south, self.west, self.north, self.east = south, west, north, east
        self.city = city.strip()
        self.country_code = country_code.upper()
        self.timeout_seconds = timeout_seconds
        self.max_elements = max_elements
        self.user_agent = user_agent
        self.tags = tuple(dict.fromkeys(tags))
        self._request_lock = asyncio.Lock()

    def build_query(self) -> str:
        bbox = f"{self.south},{self.west},{self.north},{self.east}"
        selectors = "".join(f'nwr["{tag}"]({bbox});' for tag in self.tags)
        return (
            f"[out:json][timeout:{self.timeout_seconds}];"
            f"({selectors});"
            "out tags center;"
        )

    async def extract(self, context: ExtractionContext) -> tuple[ExtractedRecord, ...]:
        if context.source.source_id != self.source_id:
            raise PermanentExtractionError("source_id در context با Adapter هم‌خوان نیست")
        async with self._request_lock:
            await context.rate_limiter.acquire()
            payload = await asyncio.to_thread(self._request_json)
        elements = payload.get("elements")
        if not isinstance(elements, list):
            raise PermanentExtractionError("پاسخ Overpass فاقد آرایه elements است")
        if len(elements) > self.max_elements:
            raise PermanentExtractionError("پاسخ از سقف max_elements عبور کرده است")

        observed_at = datetime.now(timezone.utc)
        records: list[ExtractedRecord] = []
        for element in elements:
            record = self._to_record(element, observed_at)
            if record is not None:
                records.append(record)
        return tuple(records)

    def _request_json(self) -> dict[str, Any]:
        body = urllib.parse.urlencode({"data": self.build_query()}).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint,
            data=body,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read(25 * 1024 * 1024 + 1)
            if len(raw) > 25 * 1024 * 1024:
                raise PermanentExtractionError("حجم پاسخ Overpass از سقف 25 MiB بیشتر است")
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 406):
                raise PermanentExtractionError(
                    f"Overpass پاسخ HTTP {exc.code} داد؛ endpoint را متوقف و سیاست آن را بررسی کنید"
                ) from exc
            if exc.code >= 500:
                raise RetryableExtractionError(f"Overpass HTTP {exc.code}") from exc
            raise PermanentExtractionError(f"Overpass HTTP {exc.code}") from exc
        except (TimeoutError, urllib.error.URLError) as exc:
            raise RetryableExtractionError(f"خطای شبکه Overpass: {exc}") from exc

        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PermanentExtractionError("پاسخ Overpass JSON معتبر نیست") from exc
        if not isinstance(data, dict):
            raise PermanentExtractionError("ساختار ریشه پاسخ Overpass باید object باشد")
        return data

    def _to_record(
        self, element: Any, observed_at: datetime
    ) -> ExtractedRecord | None:
        if not isinstance(element, dict):
            return None
        tags = element.get("tags")
        if not isinstance(tags, dict):
            return None
        name = tags.get("name") or tags.get("name:fa") or tags.get("brand")
        if not isinstance(name, str) or not name.strip():
            return None

        element_type = element.get("type")
        element_id = element.get("id")
        if element_type not in ("node", "way", "relation") or not isinstance(element_id, int):
            return None
        source_record_id = f"{element_type}/{element_id}"
        source_url = f"https://www.openstreetmap.org/{element_type}/{element_id}"

        coordinates = element.get("center") if isinstance(element.get("center"), dict) else element
        latitude = coordinates.get("lat")
        longitude = coordinates.get("lon")
        if not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float)):
            latitude = longitude = None

        category_key = next((key for key in self.tags if tags.get(key)), None)
        category = f"{category_key}:{tags[category_key]}" if category_key else None
        street = tags.get("addr:street")
        house_number = tags.get("addr:housenumber")
        address = " ".join(part for part in (street, house_number) if isinstance(part, str)) or None
        phone = tags.get("contact:phone") or tags.get("phone")
        website = tags.get("contact:website") or tags.get("website")
        email = tags.get("contact:email") or tags.get("email")

        raw_json = json.dumps(element, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        payload_hash = hashlib.sha256(raw_json.encode("utf-8")).hexdigest()
        fields = {
            "name": name,
            "category": category,
            "phone": phone,
            "website": website,
            "email": email,
            "address": address,
            "city": self.city,
            "country_code": self.country_code,
            "latitude": latitude,
            "longitude": longitude,
        }
        provenance = {
            key: FieldProvenance(
                source_id=self.source_id,
                observed_at=observed_at,
                source_record_id=source_record_id,
                source_url=source_url,
                confidence=1.0,
                license_id=LICENSE_ID,
            )
            for key, value in fields.items()
            if value is not None
        }
        business = normalize_business(
            Business(
                name=name,
                category=category,
                phone=phone,
                website=website,
                email=email,
                address=address,
                city=self.city,
                country_code=self.country_code,
                latitude=latitude,
                longitude=longitude,
                provenance=provenance,
                attributes={
                    "osm_type": element_type,
                    "osm_id": element_id,
                    "osm_tags": tags,
                },
                first_seen_at=observed_at,
                last_seen_at=observed_at,
            )
        )
        link = BusinessSource(
            business_id=business.business_id,
            source_id=self.source_id,
            source_record_id=source_record_id,
            source_url=source_url,
            observed_at=observed_at,
            raw_payload_hash=payload_hash,
        )
        return ExtractedRecord(business=business, source_record=link)
