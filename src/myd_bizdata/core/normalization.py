"""نرمال‌سازی محافظه‌کارانه و مستقل از زبان/منبع."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import replace

from .models import Business

_TRANSLATION = str.maketrans({
    "ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه",
    "ؤ": "و", "إ": "ا", "أ": "ا", "ٱ": "ا",
    "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4",
    "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4",
    "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
})


def normalize_text(value: str | None) -> str | None:
    if value is None:
        return None
    value = unicodedata.normalize("NFKC", value).translate(_TRANSLATION)
    value = value.replace("\u200c", " ").replace("\u200f", "").replace("\u200e", "")
    value = re.sub(r"\s+", " ", value).strip()
    return value or None


def normalize_phone(value: str | None) -> str | None:
    if value is None:
        return None
    digits = "".join(ch for ch in value.translate(_TRANSLATION) if ch.isdigit())
    return digits or None


def normalize_business(business: Business) -> Business:
    """مقادیر متنی را پاک‌سازی می‌کند؛ داده اصلی ورودی را درجا تغییر نمی‌دهد."""
    result = replace(business)
    for field_name in (
        "name", "legal_name", "category", "description", "website", "email",
        "address", "city", "region", "country_code", "postal_code",
    ):
        setattr(result, field_name, normalize_text(getattr(result, field_name)))
    result.phone = normalize_phone(result.phone)
    result.country_code = result.country_code.upper() if result.country_code else None
    result.provenance = dict(business.provenance)
    result.attributes = dict(business.attributes)
    return result
