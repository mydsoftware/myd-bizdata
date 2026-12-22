"""اعتبارسنجی ساختاری مدل دامنه."""

from __future__ import annotations

from dataclasses import dataclass

from .models import Business


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    field: str
    code: str
    message: str


def validate_business(business: Business) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    if not isinstance(business.name, str) or not business.name.strip():
        issues.append(ValidationIssue("name", "required", "نام کسب‌وکار الزامی است"))

    for field_name in ("first_seen_at", "last_seen_at"):
        value = getattr(business, field_name)
        if value.tzinfo is None:
            issues.append(ValidationIssue(field_name, "timezone_required", "زمان باید timezone-aware باشد"))

    if business.first_seen_at.tzinfo and business.last_seen_at.tzinfo:
        if business.last_seen_at < business.first_seen_at:
            issues.append(ValidationIssue("last_seen_at", "before_first_seen", "آخرین مشاهده نمی‌تواند پیش از اولین مشاهده باشد"))

    if business.latitude is not None and not -90 <= business.latitude <= 90:
        issues.append(ValidationIssue("latitude", "out_of_range", "عرض جغرافیایی باید بین 90- و 90 باشد"))
    if business.longitude is not None and not -180 <= business.longitude <= 180:
        issues.append(ValidationIssue("longitude", "out_of_range", "طول جغرافیایی باید بین 180- و 180 باشد"))
    if (business.latitude is None) != (business.longitude is None):
        issues.append(ValidationIssue("coordinates", "incomplete_pair", "عرض و طول جغرافیایی باید با هم ثبت شوند"))

    if business.country_code and (
        len(business.country_code) != 2 or not business.country_code.isalpha()
    ):
        issues.append(ValidationIssue("country_code", "invalid_country_code", "کد کشور باید دو حرف باشد"))

    for field_name, provenance in business.provenance.items():
        if not hasattr(business, field_name):
            issues.append(ValidationIssue(f"provenance.{field_name}", "unknown_field", "منشأ به فیلد ناشناخته اشاره می‌کند"))
        if not provenance.source_id.strip():
            issues.append(ValidationIssue(f"provenance.{field_name}", "missing_source", "شناسه منبع الزامی است"))

    return issues
