"""Real PostgreSQL integration tests; skipped outside configured CI/test DB."""
import os
import unittest
from uuid import uuid4

import psycopg

from myd_bizdata.api.repository import PostgresBusinessRepository

@unittest.skipUnless(os.getenv("DATABASE_URL"), "DATABASE_URL is not configured")
class PostgresRepositoryIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.business_id = uuid4()
        cls.source_id = "integration.test"
        cls.repository = PostgresBusinessRepository(os.environ["DATABASE_URL"])
        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            conn.execute(
                "INSERT INTO source_registry (source_id,name,kind,license_id,enabled,reviewed_at) "
                "VALUES (%s,%s,%s,%s,%s,now()) ON CONFLICT (source_id) DO NOTHING",
                [cls.source_id, "Integration Test", "manual", "test-license", True],
            )
            conn.execute(
                "INSERT INTO businesses (business_id,name,category,phone,address,city,region,"
                "country_code,latitude,longitude,is_active,first_seen_at,last_seen_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now(),now())",
                [cls.business_id, "فروشگاه آزمایشی", "shop:convenience", "09121234567",
                 "خیابان نمونه", "دزفول", "خوزستان", "IR", 32.4, 48.4, True],
            )
            conn.execute(
                "INSERT INTO business_sources (business_id,source_id,source_record_id,source_url,"
                "observed_at,raw_payload_hash) VALUES (%s,%s,%s,%s,now(),%s)",
                [cls.business_id, cls.source_id, "test/1",
                 "https://example.test/business/1", "a" * 64],
            )
            conn.execute(
                "INSERT INTO business_field_provenance (business_id,field_name,source_id,"
                "source_record_id,source_url,observed_at,confidence,license_id) "
                "VALUES (%s,%s,%s,%s,%s,now(),%s,%s)",
                [cls.business_id, "name", cls.source_id, "test/1",
                 "https://example.test/business/1", 1.0, "test-license"],
            )

    @classmethod
    def tearDownClass(cls):
        with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
            conn.execute("DELETE FROM businesses WHERE business_id=%s", [cls.business_id])
            conn.execute("DELETE FROM source_registry WHERE source_id=%s", [cls.source_id])

    def test_search_filters_pagination_and_persian_phone(self):
        rows,total=self.repository.search(q="۰۹۱۲",category="shop:convenience",
            city="دزفول",region="خوزستان",country_code="IR",active=True,
            south=32.0,west=48.0,north=33.0,east=49.0,limit=1,offset=0)
        self.assertEqual(total,1)
        self.assertEqual(rows[0]["business_id"],self.business_id)
        self.assertEqual(self.repository.search(limit=1,offset=1)[1],1)

    def test_detail_returns_sources_and_field_provenance(self):
        item=self.repository.get(self.business_id)
        self.assertEqual(item["name"],"فروشگاه آزمایشی")
        self.assertEqual(item["sources"][0]["source_record_id"],"test/1")
        self.assertEqual(item["provenance"][0]["field_name"],"name")
        self.assertEqual(item["provenance"][0]["license_id"],"test-license")

    def test_stats_and_facets_read_postgres_data(self):
        stats=self.repository.stats()
        facets=self.repository.facets()
        self.assertGreaterEqual(stats["total"],1)
        self.assertIn("دزفول",facets["cities"])
        self.assertIn("خوزستان",facets["regions"])


if __name__ == "__main__":
    unittest.main()
