import asyncio
import threading
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from myd_bizdata.core.registry import SourceRegistry
from myd_bizdata.sdk import ExtractionRunner, PermanentExtractionError, RetryPolicy, SourceNotApprovedError
from myd_bizdata.adapters.osm import (
    LICENSE_ID, SOURCE_ID, OpenStreetMapAdapter, build_osm_source,
)


ENDPOINT = "https://overpass.private.coffee/api/interpreter"
POLICY = "https://overpass.private.coffee/terms"


def approved_source():
    return build_osm_source(
        endpoint=ENDPOINT,
        endpoint_policy_url=POLICY,
        reviewed_at=datetime.now(timezone.utc),
        enabled=True,
    )


def adapter(**kwargs):
    return OpenStreetMapAdapter(
        endpoint=ENDPOINT,
        south=32.35,
        west=48.35,
        north=32.45,
        east=48.50,
        city="دزفول",
        **kwargs,
    )


class OSMAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_source_is_disabled_until_explicit_review(self):
        source = build_osm_source(endpoint=ENDPOINT, endpoint_policy_url=POLICY)
        self.assertFalse(source.enabled)
        self.assertIsNone(source.reviewed_at)
        self.assertEqual(source.license_id, LICENSE_ID)

    async def test_invalid_endpoint_and_bbox_are_rejected(self):
        with self.assertRaises(ValueError):
            OpenStreetMapAdapter(
                endpoint="http://example.com/api",
                south=0, west=0, north=1, east=1, city="X",
            )
        with self.assertRaises(ValueError):
            OpenStreetMapAdapter(
                endpoint=ENDPOINT,
                south=2, west=0, north=1, east=1, city="X",
            )

    async def test_query_is_bounded_and_uses_allowlisted_tags(self):
        query = adapter().build_query()
        self.assertIn("32.35,48.35,32.45,48.5", query)
        self.assertIn('nwr["shop"]', query)
        self.assertIn("[out:json]", query)
        self.assertIn("out tags center;", query)
        with self.assertRaises(ValueError):
            OpenStreetMapAdapter(
                endpoint=ENDPOINT, south=0, west=0, north=2, east=1, city="X"
            )
        with self.assertRaises(ValueError):
            adapter(tags=('name")];out;(',))

    async def test_maps_osm_element_to_business_with_field_provenance(self):
        instance = adapter()
        payload = {
            "elements": [{
                "type": "node", "id": 123, "lat": 32.4, "lon": 48.4,
                "tags": {
                    "name": "کافه نمونه", "amenity": "cafe",
                    "phone": "+98 641 1234567", "website": "https://example.test",
                    "addr:street": "خیابان نمونه", "addr:housenumber": "۱۲",
                },
            }]
        }
        with patch.object(instance, "_request_json", return_value=payload):
            runner = ExtractionRunner(
                SourceRegistry([approved_source()]),
                retry_policy=RetryPolicy(max_attempts=1),
                min_interval_seconds=0,
            )
            report = await runner.run(instance)

        self.assertEqual(report.record_count, 1)
        record = report.records[0]
        self.assertEqual(record.business.name, "کافه نمونه")
        self.assertEqual(record.business.category, "amenity:cafe")
        self.assertEqual(record.business.phone, "986411234567")
        self.assertEqual(record.business.city, "دزفول")
        self.assertEqual(record.business.latitude, 32.4)
        self.assertEqual(record.source_record.source_record_id, "node/123")
        self.assertEqual(record.source_record.source_id, SOURCE_ID)
        self.assertEqual(len(record.source_record.raw_payload_hash), 64)
        self.assertEqual(record.business.provenance["name"].license_id, LICENSE_ID)
        self.assertEqual(record.business.provenance["latitude"].source_record_id, "node/123")

    async def test_unnamed_and_malformed_elements_are_skipped(self):
        instance = adapter()
        payload = {"elements": [
            {"type": "node", "id": 1, "lat": 1, "lon": 1, "tags": {"shop": "yes"}},
            {"type": "node", "id": 2, "tags": {"name": "No coordinates"}},
            None,
        ]}
        with patch.object(instance, "_request_json", return_value=payload):
            context = __import__(
                "myd_bizdata.sdk", fromlist=["ExtractionContext", "AsyncRateLimiter"]
            )
            source = approved_source()
            ctx = context.ExtractionContext(source=source, rate_limiter=context.AsyncRateLimiter(0))
            records = await instance.extract(ctx)
        self.assertEqual(len(records), 1)
        self.assertIsNone(records[0].business.latitude)

    async def test_source_registry_gate_blocks_unreviewed_osm(self):
        source = build_osm_source(endpoint=ENDPOINT, endpoint_policy_url=POLICY)
        with patch.object(adapter(), "_request_json", return_value={"elements": []}):
            runner = ExtractionRunner(SourceRegistry([source]), min_interval_seconds=0)
            with self.assertRaises(SourceNotApprovedError):
                await runner.run(adapter())

    async def test_invalid_response_shape_is_rejected(self):
        instance = adapter()
        with patch.object(instance, "_request_json", return_value={"elements": "bad"}):
            source = approved_source()
            from myd_bizdata.sdk import AsyncRateLimiter, ExtractionContext
            with self.assertRaises(PermanentExtractionError):
                await instance.extract(ExtractionContext(source, AsyncRateLimiter(0)))


    async def test_requests_from_same_adapter_instance_are_serialized(self):
        instance = adapter()
        active = 0
        maximum = 0
        guard = threading.Lock()

        def fake_request():
            nonlocal active, maximum
            with guard:
                active += 1
                maximum = max(maximum, active)
            time.sleep(0.03)
            with guard:
                active -= 1
            return {"elements": []}

        source = approved_source()
        from myd_bizdata.sdk import AsyncRateLimiter, ExtractionContext
        context = ExtractionContext(source, AsyncRateLimiter(0))
        with patch.object(instance, "_request_json", side_effect=fake_request):
            await asyncio.gather(instance.extract(context), instance.extract(context))
        self.assertEqual(maximum, 1)

    async def test_overpass_429_is_not_retried_inside_adapter(self):
        instance = adapter()
        import urllib.error
        error = urllib.error.HTTPError(ENDPOINT, 429, "Too Many Requests", {}, None)
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(PermanentExtractionError):
                await asyncio.to_thread(instance._request_json)


if __name__ == "__main__":
    unittest.main()
