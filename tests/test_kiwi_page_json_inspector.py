import json
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
EXT = ROOT / "tools" / "page-json-inspector-android" / "kiwi-extension"


class KiwiExtensionTests(unittest.TestCase):
    def test_manifest_uses_minimal_permissions(self):
        manifest = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["manifest_version"], 3)
        self.assertEqual(manifest["action"]["default_popup"], "popup.html")
        self.assertEqual(set(manifest["permissions"]), {"activeTab", "scripting"})
        self.assertNotIn("host_permissions", manifest)

    def test_extension_files_are_present_and_nonempty(self):
        for name in ("popup.html", "popup.js", "capture.js", "README.fa.md"):
            path = EXT / name
            self.assertTrue(path.is_file(), name)
            self.assertGreater(path.stat().st_size, 0, name)

    def test_capture_matches_shared_schema_contract(self):
        capture = (EXT / "capture.js").read_text(encoding="utf-8")
        for field in (
            "schema_version", "captured_at", "page", "metadata", "dom",
            "visible_text", "links", "forms", "embedded_json", "network_json",
            "html_snapshot", "html_truncated",
        ):
            self.assertIn(field, capture)
        self.assertIn("network_json:[]", capture)
        self.assertIn("contactButton.click()", capture)
        self.assertIn("contact_action:contactAction", capture)
        self.assertIn("Displayed phone numbers are redacted", capture)
        self.assertIn("[0-9۰-۹٠-٩]", capture)
        self.assertIn("[0۰٠][9۹٩]", capture)
        self.assertIn("[0-8۱-۸١-٨]", capture)
        self.assertIn("html_snapshot:html", capture)
        self.assertIn("visible_text:(document.body?.innerText||\"\").slice(0,MAX_TEXT)", capture)


if __name__ == "__main__":
    unittest.main()
