"""سرویس یکپارچه Parse و ذخیره‌سازی خروجی JSON آگهی دیوار."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Mapping

from myd_bizdata.adapters.divar_json import (
    ConsentGrant,
    DivarAdSnapshot,
    parse_divar_snapshot,
)
from myd_bizdata.ingestion.repository import IngestionRepository


class DivarJsonIngestionService:
    """Parse یک snapshot و ذخیره آگهی/تماس‌ها در PostgreSQL."""

    def __init__(self, repository: IngestionRepository) -> None:
        self.repository = repository

    def ingest(
        self,
        payload: Mapping[str, Any],
        *,
        expected_ad_id: str,
        consent_grants: Iterable[ConsentGrant] = (),
        advertiser_id: str | None = None,
        now: datetime | None = None,
    ) -> tuple[DivarAdSnapshot, dict[str, int]]:
        snapshot = parse_divar_snapshot(
            payload,
            expected_ad_id=expected_ad_id,
            consent_grants=consent_grants,
            advertiser_id=advertiser_id,
            now=now,
        )
        counts = self.repository.persist_divar_snapshot(snapshot)
        return snapshot, counts
