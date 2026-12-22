import io
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from myd_bizdata.api.app import app, get_repository, get_ingestion_repository


class FakeRepository:
    def __init__(self):
        self.items = [{
            "business_id": uuid4(), "name": "فروشگاه نمونه", "category": "shop:convenience",
            "phone": "+989121234567", "website": "https://example.test", "address": "خیابان نمونه",
            "city": "دزفول", "region": "خوزستان", "country_code": "IR",
            "latitude": 32.4, "longitude": 48.4, "is_active": True,
            "last_seen_at": "2026-12-22T10:00:00+00:00",
        }]
    def stats(self): return {"total": 1, "geocoded": 1, "categories": 1, "cities": 1}
    def facets(self): return {"categories": ["shop:convenience"], "cities": ["دزفول"], "regions": ["خوزستان"]}
    def search(self, **kwargs): return self.items, len(self.items)
    def get(self, business_id):
        if self.items[0]["business_id"] != business_id: return None
        return {**self.items[0], "sources": [], "provenance": []}


class FakeIngestionRepository:
    def operational_status(self, limit=25):
        return {"sources": [], "recent_runs": [], "jobs": {"queued": 2}}


class DashboardApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repository = FakeRepository()
        app.dependency_overrides[get_repository] = lambda: cls.repository
        app.dependency_overrides[get_ingestion_repository] = lambda: FakeIngestionRepository()
        cls.client = TestClient(app)
    @classmethod
    def tearDownClass(cls): app.dependency_overrides.clear()

    def test_dashboard_and_health(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("MYD BizData", response.text)
        self.assertEqual(self.client.get("/health").json()["status"], "ok")
        config = self.client.get("/api/v1/config").json()
        self.assertIn("{z}/{x}/{y}", config["map_tile_url"])
        self.assertIn("OpenStreetMap", config["map_tile_attribution"])
    def test_ingestion_operational_status(self):
        response = self.client.get("/api/v1/ops/status?limit=10")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["jobs"]["queued"], 2)

    def test_stats_facets_and_search(self):
        self.assertEqual(self.client.get("/api/v1/stats").json()["total"], 1)
        self.assertEqual(self.client.get("/api/v1/facets").json()["cities"], ["دزفول"])
        self.assertEqual(self.client.get("/api/v1/facets").json()["regions"], ["خوزستان"])
        response = self.client.get("/api/v1/businesses?q=نمونه&limit=10")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(response.json()["items"][0]["city"], "دزفول")
    def test_incomplete_or_reversed_bbox_is_rejected(self):
        self.assertEqual(self.client.get("/api/v1/businesses?south=30").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/businesses?south=40&west=48&north=30&east=49").status_code, 422)
    def test_detail_and_missing_record(self):
        business_id = self.repository.items[0]["business_id"]
        self.assertEqual(self.client.get(f"/api/v1/businesses/{business_id}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/v1/businesses/{uuid4()}").status_code, 404)
    def test_csv_export_is_utf8_bom_and_formula_safe(self):
        self.repository.items[0]["name"] = "=HYPERLINK(1)"
        response = self.client.get("/api/v1/businesses/export.csv")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(bytes([239, 187, 191])))
        self.assertIn(b"'=HYPERLINK(1)", response.content)
    def test_csv_export_neutralizes_tab_prefixed_cells(self):
        self.repository.items[0]["name"] = "\t=1+1"
        response = self.client.get("/api/v1/businesses/export.csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"'\t=1+1", response.content)

    def test_xlsx_export_is_valid_and_formula_safe(self):
        self.repository.items[0]["name"] = "=1+1"
        response = self.client.get("/api/v1/businesses/export.xlsx")
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(io.BytesIO(response.content), read_only=True)
        self.assertEqual(workbook.active["B2"].value, "'=1+1")


if __name__ == "__main__": unittest.main()