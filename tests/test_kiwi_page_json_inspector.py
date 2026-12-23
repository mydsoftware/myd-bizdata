import json
from pathlib import Path


ROOT = Path(__file__).parents[1]
EXT = ROOT / "tools" / "page-json-inspector-android" / "kiwi-extension"


def test_kiwi_extension_manifest_uses_minimal_permissions():
    manifest = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == 3
    assert manifest["action"]["default_popup"] == "popup.html"
    assert set(manifest["permissions"]) == {"activeTab", "scripting"}
    assert "host_permissions" not in manifest


def test_kiwi_extension_files_are_present_and_nonempty():
    for name in ("popup.html", "popup.js", "capture.js", "README.fa.md"):
        path = EXT / name
        assert path.is_file()
        assert path.stat().st_size > 0


def test_kiwi_capture_matches_shared_schema_contract():
    capture = (EXT / "capture.js").read_text(encoding="utf-8")
    for field in (
        "schema_version", "captured_at", "page", "metadata", "dom",
        "visible_text", "links", "forms", "embedded_json", "network_json",
        "html_snapshot", "html_truncated",
    ):
        assert field in capture
    assert 'network_json:[]' in capture
