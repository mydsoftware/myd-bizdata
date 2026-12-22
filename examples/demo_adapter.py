"""نمونه Adapter؛ بدون اتصال شبکه و صرفاً برای نمایش قرارداد SDK."""

from datetime import datetime, timezone

from myd_bizdata.core.models import Business, BusinessSource
from myd_bizdata.sdk import ExtractionContext, ExtractedRecord


class DemoAdapter:
    source_id = "demo"

    async def extract(self, context: ExtractionContext) -> list[ExtractedRecord]:
        now = datetime.now(timezone.utc)
        business = Business(name="نمونه کسب‌وکار", city="دزفول", country_code="IR")
        link = BusinessSource(
            business_id=business.business_id,
            source_id=self.source_id,
            source_record_id="demo-001",
            source_url=None,
            observed_at=now,
        )
        return [ExtractedRecord(business=business, source_record=link)]
