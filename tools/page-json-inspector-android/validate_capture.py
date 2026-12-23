#!/usr/bin/env python3
"""Validate and summarize a JSON snapshot produced by the Android bookmarklet."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

REQUIRED_TOP_LEVEL = {
    "schema_version", "tool", "captured_at", "page", "metadata", "dom",
    "visible_text", "links", "forms", "embedded_json", "network_json",
    "javascript_errors", "html_snapshot", "html_truncated",
}

def validate(data: object) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["ریشه فایل باید یک JSON object باشد."]
    missing = sorted(REQUIRED_TOP_LEVEL - data.keys())
    if missing:
        errors.append("فیلدهای الزامی وجود ندارند: " + ", ".join(missing))
    if data.get("schema_version") != "1.0":
        errors.append("schema_version پشتیبانی‌شده باید 1.0 باشد.")
    for key in ("metadata", "links", "forms", "embedded_json", "network_json", "javascript_errors"):
        if key in data and not isinstance(data[key], list):
            errors.append(f"{key} باید آرایه باشد.")
    if "page" in data and not isinstance(data["page"], dict):
        errors.append("page باید object باشد.")
    if "dom" in data and not isinstance(data["dom"], dict):
        errors.append("dom باید object باشد.")
    return errors

def main() -> int:
    parser = argparse.ArgumentParser(description="اعتبارسنجی snapshot ابزار MYD Page JSON Inspector")
    parser.add_argument("json_file", type=Path, help="مسیر فایل JSON")
    args = parser.parse_args()
    try:
        data = json.loads(args.json_file.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"خطا در خواندن JSON: {exc}")
        return 2
    errors = validate(data)
    if errors:
        print("فایل معتبر نیست:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("فایل JSON از نظر قرارداد پایه معتبر است.")
    print(f"عنوان صفحه: {data['page'].get('title') or '(بدون عنوان)'}")
    print(f"URL: {data['page'].get('final_url') or '(نامشخص)'}")
    print(f"گره‌های DOM: {data['dom'].get('node_count', 0)}")
    print(f"JSON تعبیه‌شده: {len(data['embedded_json'])}")
    print(f"لینک‌ها: {len(data['links'])}")
    print(f"حجم HTML: {len(data.get('html_snapshot') or '')} کاراکتر")
    print("یادآوری: پیش از ارسال فایل، محتوای آن را از نظر اطلاعات شخصی بازبینی کنید.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
