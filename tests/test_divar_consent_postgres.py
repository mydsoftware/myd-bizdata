"""PostgreSQL integration tests for Divar consent enforcement."""
import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import psycopg

from myd_bizdata.adapters.divar_json import ConsentGrant, parse_divar_snapshot
from myd_bizdata.ingestion.repository import IngestionRepository

DATABASE_URL = os.getenv("DATABASE_URL")


@unittest.skipUnless(DATABASE_URL, "DATABASE_URL is not configured")
class DivarConsentPostgresTests(unittest.TestCase):
    def setUp(self):
        self.ad_id = "test-" + uuid4().hex[:16]
        self.advertiser_id = "agent-" + uuid4().hex[:12]
        self.grant_id = uuid4()
        self.now = datetime.now(timezone.utc)
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute(
                "INSERT INTO divar_ad_discoveries "
                "(ad_id,ad_url,advertiser_id,first_seen_at,last_seen_at) "
                "VALUES (%s,%s,%s,%s,%s)",
                [self.ad_id, f"https://divar.ir/v/test/{self.ad_id}",
                 self.advertiser_id, self.now, self.now],
            )

    def tearDown(self):
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute("DELETE FROM divar_ad_discoveries WHERE ad_id=%s", [self.ad_id])
            conn.execute("DELETE FROM divar_contact_consents WHERE grant_id=%s", [self.grant_id])

    def _grant(self, *, scope="ad", ad_id=None, advertiser_id=None):
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute(
                "INSERT INTO divar_contact_consents "
                "(grant_id,scope,ad_id,advertiser_id,evidence_ref,granted_at) "
                "VALUES (%s,%s,%s,%s,%s,%s)",
                [self.grant_id, scope, ad_id, advertiser_id,
                 "reviewed-consent-evidence", self.now],
            )

    def _contact(self, grant_id=None, ad_id=None, phone="09123456789", kind="mobile"):
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute(
                "INSERT INTO divar_ad_contacts "
                "(contact_id,ad_id,phone_normalized,phone_kind,consent_grant_id,"
                "source_path,confidence,observed_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                [uuid4(), ad_id or self.ad_id, phone, kind, grant_id or self.grant_id,
                 "links[0].text", 0.99, self.now],
            )

    def _parsed_snapshot(self, *, with_parser_consent):
        data = {
            "captured_at": self.now.isoformat(),
            "page": {
                "url": f"https://divar.ir/v/test/{self.ad_id}",
                "title": "آگهی تست",
            },
            "links": [{
                "text": "تماس با ۰۹۱۲۳۴۵۶۷۸۹",
                "href": "tel:[PHONE_REDACTED]",
            }],
            "embedded_json": [],
            "html_snapshot": "",
        }
        grants = ()
        if with_parser_consent:
            grants = (ConsentGrant(
                grant_id=str(self.grant_id),
                scope="ad",
                evidence_ref="reviewed-consent-evidence",
                granted_at=self.now - timedelta(seconds=1),
                ad_id=self.ad_id,
            ),)
        return parse_divar_snapshot(
            data,
            expected_ad_id=self.ad_id,
            consent_grants=grants,
            advertiser_id=self.advertiser_id,
            now=self.now,
        )

    def test_repository_persists_consented_phone_and_deduplicates(self):
        self._grant(ad_id=self.ad_id)
        snapshot = self._parsed_snapshot(with_parser_consent=True)
        repository = IngestionRepository(DATABASE_URL)
        first = repository.persist_divar_snapshot(snapshot)
        second = repository.persist_divar_snapshot(snapshot)
        self.assertEqual(first["contacts_inserted"], 1)
        self.assertEqual(second["contacts_updated"], 1)
        with psycopg.connect(DATABASE_URL) as conn:
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM divar_ad_contacts WHERE ad_id=%s",
                [self.ad_id],
            ).fetchone()[0], 1)
            row = conn.execute(
                "SELECT phone_normalized,source_path FROM active_divar_ad_contacts "
                "WHERE ad_id=%s",
                [self.ad_id],
            ).fetchone()
            self.assertEqual(row, ("09123456789", "links[0].text"))

    def test_repository_saves_ad_but_not_phone_without_consent(self):
        snapshot = self._parsed_snapshot(with_parser_consent=False)
        repository = IngestionRepository(DATABASE_URL)
        result = repository.persist_divar_snapshot(snapshot)
        self.assertEqual(result["ads_updated"], 1)
        with psycopg.connect(DATABASE_URL) as conn:
            self.assertEqual(conn.execute(
                "SELECT contact_status FROM divar_ad_discoveries WHERE ad_id=%s",
                [self.ad_id],
            ).fetchone()[0], "consent_required")
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM divar_ad_contacts WHERE ad_id=%s",
                [self.ad_id],
            ).fetchone()[0], 0)

    def test_repository_requires_database_grant_even_if_parser_was_authorized(self):
        snapshot = self._parsed_snapshot(with_parser_consent=True)
        repository = IngestionRepository(DATABASE_URL)
        with self.assertRaises(PermissionError):
            repository.persist_divar_snapshot(snapshot)
        with psycopg.connect(DATABASE_URL) as conn:
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM divar_ad_contacts WHERE ad_id=%s",
                [self.ad_id],
            ).fetchone()[0], 0)

    def test_single_ad_consent_allows_contact_then_revocation_purges_it(self):
        self._grant(ad_id=self.ad_id)
        self._contact()
        with psycopg.connect(DATABASE_URL) as conn:
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM active_divar_ad_contacts WHERE ad_id=%s",
                [self.ad_id],
            ).fetchone()[0], 1)
            conn.execute(
                "UPDATE divar_contact_consents SET revoked_at=now() WHERE grant_id=%s",
                [self.grant_id],
            )
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM divar_ad_contacts WHERE ad_id=%s",
                [self.ad_id],
            ).fetchone()[0], 0)

    def test_single_ad_grant_cannot_be_used_for_another_ad(self):
        other_ad = "other-" + uuid4().hex[:16]
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute(
                "INSERT INTO divar_ad_discoveries "
                "(ad_id,ad_url,first_seen_at,last_seen_at) VALUES (%s,%s,now(),now())",
                [other_ad, f"https://divar.ir/v/test/{other_ad}"],
            )
        try:
            self._grant(ad_id=self.ad_id)
            with self.assertRaises(psycopg.Error):
                self._contact(ad_id=other_ad)
        finally:
            with psycopg.connect(DATABASE_URL) as conn:
                conn.execute("DELETE FROM divar_ad_discoveries WHERE ad_id=%s", [other_ad])

    def test_group_allowlist_removal_purges_contact(self):
        self._grant(scope="advertiser", advertiser_id=self.advertiser_id)
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute(
                "INSERT INTO divar_contact_consent_ads (grant_id,ad_id) VALUES (%s,%s)",
                [self.grant_id, self.ad_id],
            )
        self._contact()
        with psycopg.connect(DATABASE_URL) as conn:
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM active_divar_ad_contacts WHERE ad_id=%s",
                [self.ad_id],
            ).fetchone()[0], 1)
            conn.execute(
                "DELETE FROM divar_contact_consent_ads WHERE grant_id=%s AND ad_id=%s",
                [self.grant_id, self.ad_id],
            )
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM divar_ad_contacts WHERE ad_id=%s",
                [self.ad_id],
            ).fetchone()[0], 0)

    def test_consent_evidence_cannot_be_rewritten(self):
        self._grant(ad_id=self.ad_id)
        with self.assertRaises(psycopg.Error):
            with psycopg.connect(DATABASE_URL) as conn:
                conn.execute(
                    "UPDATE divar_contact_consents SET evidence_ref='rewritten' WHERE grant_id=%s",
                    [self.grant_id],
                )

    def test_invalid_phone_kind_pair_is_rejected(self):
        self._grant(ad_id=self.ad_id)
        with self.assertRaises(psycopg.Error):
            self._contact(phone="02112345678", kind="mobile")


if __name__ == "__main__":
    unittest.main()
