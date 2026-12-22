from datetime import datetime, timezone, timedelta
from uuid import uuid4
import unittest

from myd_bizdata.core import (
    Business, BusinessSource, FieldProvenance, SourceDefinition, SourceKind,
    SourceRegistry, business_fingerprint, normalize_business, normalize_text,
    same_business, validate_business,
)


class NormalizationTests(unittest.TestCase):
    def test_persian_arabic_and_digits(self):
        self.assertEqual(normalize_text("  كافى‌نت ۱۲۳ "), "کافی نت 123")

    def test_phone_digits(self):
        item = normalize_business(Business(name="الف", phone="+۹۸ (۰۹۱۲) ۱۲۳-۴۵۶۷"))
        self.assertEqual(item.phone, "9809121234567")

    def test_does_not_mutate_input(self):
        original = Business(name="  كسب  ", city=" دزفول ")
        normalized = normalize_business(original)
        self.assertEqual(original.name, "  كسب  ")
        self.assertEqual(normalized.name, "کسب")


class ValidationTests(unittest.TestCase):
    def test_valid_business(self):
        self.assertEqual(validate_business(Business(name="فروشگاه", city="دزفول")), [])

    def test_invalid_coordinates_and_time(self):
        now = datetime.now(timezone.utc)
        item = Business(name="الف", latitude=100, longitude=20,
                        first_seen_at=now, last_seen_at=now - timedelta(days=1))
        codes = {issue.code for issue in validate_business(item)}
        self.assertIn("out_of_range", codes)
        self.assertIn("before_first_seen", codes)

    def test_coordinate_pair_required(self):
        item = Business(name="الف", latitude=32.4)
        self.assertIn("incomplete_pair", {x.code for x in validate_business(item)})


class ProvenanceAndRegistryTests(unittest.TestCase):
    def test_provenance_requires_timezone_and_valid_confidence(self):
        with self.assertRaises(ValueError):
            FieldProvenance(source_id="osm", observed_at=datetime.now())
        with self.assertRaises(ValueError):
            FieldProvenance(source_id="osm", observed_at=datetime.now(timezone.utc), confidence=1.2)

    def test_registry_requires_review_to_be_usable(self):
        source = SourceDefinition("directory", "دایرکتوری", SourceKind.OFFICIAL_DIRECTORY,
                                  None, "license-pending", enabled=True)
        registry = SourceRegistry([source])
        self.assertFalse(registry.is_usable("directory"))
        reviewed = SourceDefinition("official", "رسمی", SourceKind.OFFICIAL_API,
                                    None, "terms-reviewed", enabled=True,
                                    reviewed_at=datetime.now(timezone.utc))
        registry.register(reviewed)
        self.assertTrue(registry.is_usable("official"))
        with self.assertRaises(ValueError):
            registry.register(reviewed)

    def test_business_source_requires_aware_timestamp(self):
        with self.assertRaises(ValueError):
            BusinessSource(uuid4(), "src", "record-1", None, datetime.now())


class DedupTests(unittest.TestCase):
    def test_stable_fingerprint_and_same_business(self):
        a = Business(name=" فروشگاه كيان ", city="دزفول", country_code="ir")
        b = Business(name="فروشگاه کیان", city="دزفول", country_code="IR")
        self.assertEqual(business_fingerprint(a), business_fingerprint(b))
        self.assertTrue(same_business(a, b))

    def test_insufficient_identity_does_not_merge(self):
        a = Business(name="فروشگاه")
        b = Business(name="فروشگاه")
        self.assertIsNone(business_fingerprint(a))
        self.assertFalse(same_business(a, b))


if __name__ == "__main__":
    unittest.main()
