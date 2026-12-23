import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "page-json-inspector-android"
    / "validate_capture.py"
)
SPEC = importlib.util.spec_from_file_location("android_validate_capture", MODULE_PATH)
module = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(module)

class AndroidSnapshotContractTests(unittest.TestCase):
    def test_accepts_shared_schema_snapshot(self):
        sample = {
            "schema_version": "1.0", "tool": {"platform": "android-bookmarklet"},
            "captured_at": "2026-12-23T00:00:00+00:00", "page": {},
            "metadata": [], "dom": {"tree": None, "node_count": 0, "truncated": False},
            "visible_text": "", "links": [], "forms": [], "embedded_json": [],
            "network_json": [], "javascript_errors": [], "html_snapshot": "",
            "html_truncated": False,
        }
        self.assertEqual(module.validate(sample), [])

    def test_reports_missing_fields(self):
        errors = module.validate({"schema_version": "1.0"})
        self.assertTrue(any("فیلدهای الزامی" in error for error in errors))

    def test_rejects_wrong_schema_version(self):
        sample = {key: [] for key in module.REQUIRED_TOP_LEVEL}
        sample.update({"schema_version": "2.0", "page": {}, "dom": {}})
        self.assertTrue(any("schema_version" in error for error in module.validate(sample)))

    def test_rejects_non_list_collections(self):
        sample = {
            "schema_version": "1.0", "tool": {}, "captured_at": "", "page": {},
            "metadata": {}, "dom": {}, "visible_text": "", "links": [],
            "forms": [], "embedded_json": [], "network_json": [],
            "javascript_errors": [], "html_snapshot": "", "html_truncated": False,
        }
        self.assertTrue(any("metadata باید آرایه" in error for error in module.validate(sample)))

if __name__ == "__main__":
    unittest.main()
