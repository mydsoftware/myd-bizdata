import asyncio
import unittest
from datetime import datetime, timezone
from uuid import uuid4

from myd_bizdata.core.models import (
    Business, BusinessSource, SourceDefinition, SourceKind,
)
from myd_bizdata.core.registry import SourceRegistry
from myd_bizdata.sdk import (
    AdapterContractError, AsyncRateLimiter, ExtractionFailed, ExtractionRunner,
    ExtractedRecord, PermanentExtractionError, RetryPolicy,
    RetryableExtractionError, SourceNotApprovedError,
)


NOW = datetime.now(timezone.utc)


def approved_source(source_id="demo"):
    return SourceDefinition(
        source_id=source_id,
        name="Demo source",
        kind=SourceKind.OFFICIAL_API,
        homepage="https://example.invalid",
        license_id="reviewed-test-license",
        enabled=True,
        reviewed_at=NOW,
    )


def record(source_id="demo", name="نمونه"):
    business = Business(name=name, city="دزفول")
    link = BusinessSource(
        business_id=business.business_id,
        source_id=source_id,
        source_record_id="record-1",
        source_url=None,
        observed_at=NOW,
    )
    return ExtractedRecord(business=business, source_record=link)


class DemoAdapter:
    source_id = "demo"

    def __init__(self, outcome=None):
        self.outcome = outcome
        self.calls = 0

    async def extract(self, context):
        self.calls += 1
        if isinstance(self.outcome, list):
            outcome = self.outcome.pop(0)
        else:
            outcome = self.outcome
        if isinstance(outcome, Exception):
            raise outcome
        return outcome if outcome is not None else [record()]


class OtherAdapter(DemoAdapter):
    source_id = "other"


class RetryPolicyTests(unittest.TestCase):
    def test_exponential_backoff_is_capped(self):
        policy = RetryPolicy(max_attempts=4, base_delay_seconds=2, max_delay_seconds=5)
        self.assertEqual([policy.delay_for(i) for i in (1, 2, 3, 4)], [2, 4, 5, 5])

    def test_invalid_policy_rejected(self):
        with self.assertRaises(ValueError):
            RetryPolicy(max_attempts=0)
        with self.assertRaises(ValueError):
            RetryPolicy(base_delay_seconds=4, max_delay_seconds=2)


class RunnerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.registry = SourceRegistry([approved_source()])
        self.runner = ExtractionRunner(
            self.registry,
            retry_policy=RetryPolicy(max_attempts=3, base_delay_seconds=0, max_delay_seconds=0),
            min_interval_seconds=0,
            sleep=lambda _: asyncio.sleep(0),
        )

    async def test_successful_extraction_report(self):
        adapter = DemoAdapter()
        report = await self.runner.run(adapter)
        self.assertEqual(report.record_count, 1)
        self.assertEqual(report.attempts, 1)
        self.assertEqual(report.source_id, "demo")

    async def test_unreviewed_source_is_blocked(self):
        source = SourceDefinition(
            "pending", "Pending", SourceKind.WEBSITE, None, "unknown", enabled=True
        )
        runner = ExtractionRunner(SourceRegistry([source]), min_interval_seconds=0)
        class PendingAdapter:
            source_id = "pending"
            calls = 0
            async def extract(self, context):
                self.calls += 1
                return []

        adapter = PendingAdapter()
        with self.assertRaises(SourceNotApprovedError):
            await runner.run(adapter)
        self.assertEqual(adapter.calls, 0)

    async def test_unknown_source_is_blocked(self):
        with self.assertRaises(SourceNotApprovedError):
            await self.runner.run(OtherAdapter())

    async def test_adapter_source_identity_mismatch_is_blocked(self):
        class Mismatch:
            source_id = "missing"
            async def extract(self, context):
                return []
        with self.assertRaises(SourceNotApprovedError):
            await self.runner.run(Mismatch())

    async def test_retryable_error_then_success(self):
        adapter = DemoAdapter([RetryableExtractionError("temporary"), [record()]])
        report = await self.runner.run(adapter)
        self.assertEqual(adapter.calls, 2)
        self.assertEqual(report.attempts, 2)

    async def test_permanent_error_is_not_retried(self):
        adapter = DemoAdapter(PermanentExtractionError("forbidden"))
        with self.assertRaises(PermanentExtractionError):
            await self.runner.run(adapter)
        self.assertEqual(adapter.calls, 1)

    async def test_retryable_error_stops_at_limit(self):
        adapter = DemoAdapter([RetryableExtractionError("one"),
                               RetryableExtractionError("two"),
                               RetryableExtractionError("three")])
        with self.assertRaises(ExtractionFailed) as raised:
            await self.runner.run(adapter)
        self.assertEqual(adapter.calls, 3)
        self.assertEqual(raised.exception.attempts, 3)

    async def test_wrong_source_record_is_rejected(self):
        adapter = DemoAdapter([[record(source_id="another")]])
        with self.assertRaises(AdapterContractError):
            await self.runner.run(adapter)

    async def test_invalid_business_is_rejected(self):
        adapter = DemoAdapter([[record(name="")]])
        with self.assertRaises(AdapterContractError):
            await self.runner.run(adapter)

    async def test_non_contract_record_is_rejected(self):
        adapter = DemoAdapter([[{"business": "not-a-business", "source_record": "not-a-link"}]])
        with self.assertRaises(AdapterContractError):
            await self.runner.run(adapter)

    async def test_empty_result_is_valid(self):
        report = await self.runner.run(DemoAdapter([[]]))
        self.assertEqual(report.record_count, 0)

    async def test_adapter_receives_request_limiter(self):
        class RateAwareAdapter:
            source_id = "demo"
            async def extract(self, context):
                await context.rate_limiter.acquire()
                await context.rate_limiter.acquire()
                return []

        runner = ExtractionRunner(self.registry, min_interval_seconds=0.02)
        started = asyncio.get_running_loop().time()
        await runner.run(RateAwareAdapter())
        elapsed = asyncio.get_running_loop().time() - started
        self.assertGreaterEqual(elapsed, 0.015)


class RateLimiterTests(unittest.IsolatedAsyncioTestCase):
    async def test_zero_interval_allows_acquisition(self):
        limiter = AsyncRateLimiter(0)
        await limiter.acquire()
        await limiter.acquire()

    async def test_positive_interval_is_enforced_between_requests(self):
        limiter = AsyncRateLimiter(0.02)
        started = asyncio.get_running_loop().time()
        await limiter.acquire()
        await limiter.acquire()
        elapsed = asyncio.get_running_loop().time() - started
        self.assertGreaterEqual(elapsed, 0.015)

    async def test_negative_interval_rejected(self):
        with self.assertRaises(ValueError):
            AsyncRateLimiter(-0.1)


if __name__ == "__main__":
    unittest.main()
