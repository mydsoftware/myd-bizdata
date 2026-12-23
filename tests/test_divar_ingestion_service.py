"""Tests for the Divar JSON parse-and-persist orchestration."""
import unittest
from datetime import datetime, timedelta, timezone

from myd_bizdata.adapters.divar_json import ConsentGrant
from myd_bizdata.ingestion.divar import DivarJsonIngestionService


class FakeRepository:
    def __init__(self):
        self.snapshots = []

    def persist_divar_snapshot(self, snapshot):
        self.snapshots.append(snapshot)
        return {"ads_inserted": 1, "contacts_inserted": len(snapshot.contacts)}


class DivarJsonIngestionServiceTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)
        self.ad_id = "service-test-001"
        self.payload = {
            "captured_at": self.now.isoformat(),
            "page": {
                "url": f"https://divar.ir/v/test/{self.ad_id}",
                "title": "آگهی آزمایشی",
            },
            "links": [{
                "text": "تماس با ۰۹۱۲۳۴۵۶۷۸۹",
                "href": "tel:[PHONE_REDACTED]",
            }],
            "embedded_json": [],
            "html_snapshot": "",
        }

    def test_service_parses_and_persists_consent_authorized_contact(self):
        repository = FakeRepository()
        service = DivarJsonIngestionService(repository)
        grant = ConsentGrant(
            grant_id="service-grant",
            scope="ad",
            evidence_ref="reviewed-test-consent",
            granted_at=self.now - timedelta(seconds=1),
            ad_id=self.ad_id,
        )
        snapshot, counts = service.ingest(
            self.payload,
            expected_ad_id=self.ad_id,
            consent_grants=[grant],
            now=self.now,
        )
        self.assertEqual(len(repository.snapshots), 1)
        self.assertEqual(snapshot.contacts[0].value, "09123456789")
        self.assertEqual(counts["contacts_inserted"], 1)

    def test_service_persists_ad_but_never_contact_without_consent(self):
        repository = FakeRepository()
        service = DivarJsonIngestionService(repository)
        snapshot, counts = service.ingest(
            self.payload,
            expected_ad_id=self.ad_id,
            now=self.now,
        )
        self.assertEqual(snapshot.contact_status, "consent_required")
        self.assertEqual(snapshot.contacts, ())
        self.assertEqual(counts["contacts_inserted"], 0)


if __name__ == "__main__":
    unittest.main()
