import sys
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "tools" / "page-json-inspector"
sys.path.insert(0, str(APP_DIR))

import app


class PageInspectorUtilityTests(unittest.TestCase):
    def test_accepts_http_and_https(self):
        self.assertEqual(app.validate_url("https://example.com/a"), "https://example.com/a")
        self.assertEqual(app.validate_url("http://example.com"), "http://example.com")

    def test_rejects_non_http_schemes(self):
        for value in ("file:///etc/passwd", "ftp://example.com", "javascript:alert(1)", "example.com"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    app.validate_url(value)

    def test_rejects_credentials_in_url(self):
        with self.assertRaises(ValueError):
            app.validate_url("https://user:pass@example.com/")

    def test_masks_sensitive_query_parameters(self):
        result = app.safe_url("https://example.com/path?token=abc123&page=2&api_key=xyz")
        self.assertIn("token=%5BREDACTED%5D", result)
        self.assertIn("page=2", result)
        self.assertIn("api_key=%5BREDACTED%5D", result)

    def test_redacts_sensitive_nested_fields_and_contact_strings(self):
        payload = {
            "title": "Public listing",
            "contact": {"phone": "+989121234567", "email": "person@example.com"},
            "description": "Call +989121234567 or person@example.com",
            "items": [{"access_token": "secret-value"}],
        }
        result = app.redact_value(payload)
        self.assertEqual(result["contact"]["phone"], "[REDACTED]")
        self.assertEqual(result["contact"]["email"], "[REDACTED]")
        self.assertEqual(result["items"][0]["access_token"], "[REDACTED]")
        self.assertNotIn("+989121234567", result["description"])
        self.assertNotIn("person@example.com", result["description"])
        self.assertEqual(result["title"], "Public listing")

    def test_can_disable_redaction_explicitly(self):
        payload = {"phone": "1234567890", "text": "person@example.com"}
        self.assertEqual(app.redact_value(payload, enabled=False), payload)


if __name__ == "__main__":
    unittest.main()
