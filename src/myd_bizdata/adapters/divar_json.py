"""Parser for Divar Page Structure JSON exports; contact extraction is consent-gated."""
from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Iterable, Mapping
from urllib.parse import urlparse

SOURCE_ID = "divar.page_json"
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_CANDIDATE = re.compile(r"(?<!\w)(?:\+?98|0)?[\s().-]*(?:[0-9۰-۹٠-٩][\s().-]*){8,12}(?!\w)")
_REDACTED = re.compile(r"\[(?:PHONE_REDACTED|REDACTED)\]", re.I)


@dataclass(frozen=True, slots=True)
class ConsentGrant:
    grant_id: str
    scope: str
    evidence_ref: str
    granted_at: datetime
    ad_id: str | None = None
    advertiser_id: str | None = None
    allowed_ad_ids: frozenset[str] = field(default_factory=frozenset)
    include_future_ads: bool = False
    expires_at: datetime | None = None
    revoked_at: datetime | None = None

    def __post_init__(self):
        if (
            self.scope not in {"ad", "advertiser"}
            or not self.grant_id.strip()
            or not self.evidence_ref.strip()
        ):
            raise ValueError("grant_id، evidence_ref و scope معتبر الزامی هستند")
        for dt in (self.granted_at, self.expires_at, self.revoked_at):
            if dt is not None and dt.tzinfo is None:
                raise ValueError("زمان‌های رضایت باید timezone-aware باشند")
        if self.scope == "ad" and (not self.ad_id or self.advertiser_id or self.include_future_ads):
            raise ValueError("رضایت تکی باید فقط ad_id داشته باشد")
        if self.scope == "advertiser" and (not self.advertiser_id or self.ad_id):
            raise ValueError("رضایت گروهی باید فقط advertiser_id داشته باشد")

    def covers(self, ad_id: str, advertiser_id: str | None, now: datetime) -> bool:
        if now.tzinfo is None or self.revoked_at is not None or self.granted_at > now:
            return False
        if self.expires_at and self.expires_at <= now:
            return False
        if self.scope == "ad":
            return self.ad_id == ad_id
        return self.advertiser_id == advertiser_id and (
            self.include_future_ads or ad_id in self.allowed_ad_ids
        )


@dataclass(frozen=True, slots=True)
class ExtractedPhone:
    value: str
    kind: str
    source_path: str
    confidence: float


@dataclass(frozen=True, slots=True)
class DivarAdSnapshot:
    ad_id: str
    url: str | None
    title: str | None
    captured_at: datetime
    advertiser_id: str | None
    contact_status: str
    contacts: tuple[ExtractedPhone, ...]
    rejected_embedded_json: int
    warnings: tuple[str, ...]
    payload_sha256: str


class _Anchors(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self.href, self.parts = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            self.href, self.parts = dict(attrs).get("href") or "", []

    def handle_data(self, data):
        if self.href is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self.href is not None:
            self.items.append((self.href, " ".join(self.parts)))
            self.href, self.parts = None, []


def normalize_iran_phone(value: str) -> tuple[str, str] | None:
    digits = "".join(c for c in value.translate(_DIGITS) if c.isdigit())
    if digits.startswith("0098"):
        digits = digits[2:]
    if digits.startswith("98") and len(digits) == 12:
        digits = "0" + digits[2:]
    elif len(digits) == 10 and digits.startswith("9"):
        digits = "0" + digits
    if len(digits) == 11 and digits.startswith("09"):
        return digits, "mobile"
    if len(digits) in {10, 11} and digits.startswith("0") and not digits.startswith("09"):
        return digits, "landline"
    return None


def _url_id(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return urlparse(value).path.rstrip("/").rsplit("/", 1)[-1] or None


def _phone_hits(value: str, path: str, confidence: float):
    if not value or _REDACTED.search(value):
        return []
    hits = []
    for match in _CANDIDATE.finditer(html.unescape(value)):
        normalized = normalize_iran_phone(match.group())
        if normalized:
            hits.append(ExtractedPhone(*normalized, path, confidence))
    return hits


def _identity_state(node: Mapping[str, Any], ad_id: str):
    keys = {"url", "@id", "canonical", "canonical_url", "post_url",
            "token", "ad_id", "post_id", "post_token"}
    present = False
    matched = False
    for key, value in node.items():
        key = str(key).lower()
        if key in keys:
            present = True
            url_keys = {"url", "@id", "canonical", "canonical_url", "post_url"}
            if (_url_id(value) == ad_id if key in url_keys else str(value) == ad_id):
                matched = True
    return present, matched


def _identity_nodes(value: Any, ad_id: str):
    matches = []
    def visit(node):
        if isinstance(node, Mapping):
            present, matched = _identity_state(node, ad_id)
            if matched:
                matches.append(node)
            elif not present:
                for child in node.values():
                    if isinstance(child, (Mapping, list)):
                        visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)
    visit(value)
    return matches


def _phone_fields(node: Any, path: str, ad_id: str):
    if isinstance(node, Mapping):
        present, matched = _identity_state(node, ad_id)
        if present and not matched:
            return
        for key, value in node.items():
            child = f"{path}.{key}"
            phone_keys = {"phone", "mobile", "telephone", "contact_phone", "phone_number"}
            if str(key).lower() in phone_keys and isinstance(value, str):
                yield from _phone_hits(value, child, .96)
            elif isinstance(value, (Mapping, list)):
                yield from _phone_fields(value, child, ad_id)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from _phone_fields(value, f"{path}[{i}]", ad_id)


def _identity(payload: Mapping[str, Any]):
    page = payload.get("page") if isinstance(payload.get("page"), Mapping) else {}
    for value in (page.get("url"), page.get("final_url"), payload.get("url")):
        token = _url_id(value)
        if token:
            return token, value
    for item in payload.get("metadata", []) if isinstance(payload.get("metadata"), list) else []:
        if (
            isinstance(item, Mapping)
            and str(item.get("property") or item.get("name") or "").lower()
            in {"og:url", "canonical"}
        ):
            token = _url_id(item.get("content"))
            if token:
                return token, item.get("content")
    return None, None


def _embedded(entry):
    if not isinstance(entry, Mapping):
        return None
    for key in ("json", "data", "content", "value", "text"):
        value = entry.get(key)
        if isinstance(value, (Mapping, list)):
            return value
        if isinstance(value, str):
            try:
                return json.loads(value)
            except (ValueError, TypeError):
                continue
    return entry


def parse_divar_snapshot(payload: Mapping[str, Any], *, expected_ad_id: str,
                         consent_grants: Iterable[ConsentGrant] = (),
                         advertiser_id: str | None = None,
                         now: datetime | None = None) -> DivarAdSnapshot:
    if not re.fullmatch(r"[A-Za-z0-9_-]{4,64}", expected_ad_id or ""):
        raise ValueError("expected_ad_id نامعتبر است")
    if not isinstance(payload, Mapping):
        raise TypeError("payload باید یک شیء JSON باشد")
    actual_id, url = _identity(payload)
    if actual_id != expected_ad_id:
        raise ValueError("شناسه آگهی فایل JSON با expected_ad_id مطابقت ندارد")
    page = payload.get("page") if isinstance(payload.get("page"), Mapping) else {}
    try:
        captured = datetime.fromisoformat(str(payload.get("captured_at")).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        captured = datetime.now(timezone.utc)
    if captured.tzinfo is None:
        captured = captured.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now باید timezone-aware باشد")
    authorized = any(g.covers(expected_ad_id, advertiser_id, now) for g in consent_grants)
    hits, rejected = [], 0
    links = payload.get("links") if isinstance(payload.get("links"), list) else []
    for i, link in enumerate(links):
        if not isinstance(link, Mapping):
            continue
        href, text = str(link.get("href") or ""), str(link.get("text") or "")
        if href.lower().startswith(("tel:", "sms:")):
            hits += _phone_hits(href.split(":", 1)[1], f"links[{i}].href", .99)
            hits += _phone_hits(text, f"links[{i}].text", .99)
    markup = payload.get("html_snapshot")
    if isinstance(markup, str):
        parser = _Anchors()
        parser.feed(markup)
        for i, (href, text) in enumerate(parser.items):
            if href.lower().startswith(("tel:", "sms:")):
                hits += _phone_hits(href.split(":", 1)[1], f"html_snapshot.anchor[{i}].href", .99)
                hits += _phone_hits(text, f"html_snapshot.anchor[{i}].text", .99)
    embedded = (
        payload.get("embedded_json")
        if isinstance(payload.get("embedded_json"), list)
        else []
    )
    for i, entry in enumerate(embedded):
        node = _embedded(entry)
        matches = _identity_nodes(node, expected_ad_id) if node is not None else []
        if not matches:
            rejected += 1
        for j, match in enumerate(matches):
            hits.extend(_phone_fields(match, f"embedded_json[{i}].match[{j}]", expected_ad_id))
    unique = {}
    for hit in hits:
        if hit.value not in unique or hit.confidence > unique[hit.value].confidence:
            unique[hit.value] = hit
    warnings = []
    if unique and not authorized:
        warnings.append("شماره در snapshot وجود دارد اما رضایت معتبر برای این آگهی ثبت نشده است.")
    if rejected:
        warnings.append(
            f"{rejected} مورد embedded_json به دلیل عدم تطابق شناسه آگهی نادیده گرفته شد."
        )
    contacts = tuple(sorted(unique.values(), key=lambda item: item.value)) if authorized else ()
    status = (
        "consented_contact" if contacts
        else ("consent_required" if unique else "phone_unavailable")
    )
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode()
    return DivarAdSnapshot(expected_ad_id, url, page.get("title"), captured, advertiser_id,
        status, contacts, rejected, tuple(warnings), hashlib.sha256(raw).hexdigest()
    )


def load_consent_grants(data: Mapping[str, Any]) -> tuple[ConsentGrant, ...]:
    rows = data.get("grants", [])
    if not isinstance(rows, list):
        raise ValueError("grants باید آرایه باشد")
    def dt(value):
        if value is None:
            return None
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("زمان رضایت باید timezone-aware باشد")
        return parsed
    grants = []
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("هر grant باید شیء باشد")
        granted = dt(row.get("granted_at"))
        allowed = row.get("allowed_ad_ids", [])
        future = row.get("include_future_ads", False)
        if not isinstance(future, bool):
            raise ValueError("include_future_ads باید boolean باشد")
        if granted is None or not isinstance(allowed, list):
            raise ValueError("granted_at و allowed_ad_ids معتبر الزامی هستند")
        grants.append(ConsentGrant(str(row.get("grant_id") or ""), str(row.get("scope") or ""),
            str(row.get("evidence_ref") or ""), granted, row.get("ad_id"), row.get("advertiser_id"),
            frozenset(str(x) for x in allowed), future,
            dt(row.get("expires_at")), dt(row.get("revoked_at"))))
    return tuple(grants)
