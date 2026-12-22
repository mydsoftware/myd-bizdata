"""تشخیص تکراری قطعی؛ بدون ادعای fuzzy matching."""

from __future__ import annotations

import hashlib
import json

from .models import Business
from .normalization import normalize_business, normalize_text


def business_fingerprint(business: Business) -> str | None:
    """اثر انگشت پایدار از ترکیب نام و موقعیت متنی.

    در نبود حداقل نام و شهر، کلید تولید نمی‌شود تا ادغام اشتباه رخ ندهد.
    """
    item = normalize_business(business)
    name = normalize_text(item.name)
    city = normalize_text(item.city)
    if not name or not city:
        return None
    payload = {
        "name": name.casefold(),
        "city": city.casefold(),
        "region": (normalize_text(item.region) or "").casefold(),
        "country_code": (item.country_code or "").upper(),
        "address": (normalize_text(item.address) or "").casefold(),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def same_business(left: Business, right: Business) -> bool:
    left_key = business_fingerprint(left)
    return left_key is not None and left_key == business_fingerprint(right)
