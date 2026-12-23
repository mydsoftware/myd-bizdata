"""Regression tests for Divar JSON parsing and consent enforcement."""
import unittest
from datetime import datetime, timedelta, timezone
from myd_bizdata.adapters.divar_json import (
    ConsentGrant,
    load_consent_grants,
    normalize_iran_phone,
    parse_divar_snapshot,
)

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)
AD_ID = "wadEGzfM"
PHONE = "09123456789"

def grant(**overrides):
    values = dict(grant_id="grant-1", scope="ad", evidence_ref="owner-confirmation-1",
                  granted_at=NOW-timedelta(minutes=1), ad_id=AD_ID)
    values.update(overrides)
    return ConsentGrant(**values)

def snapshot(**overrides):
    data = {"schema_version":"1.0", "captured_at":"2026-12-23T10:00:00Z",
            "page":{"url":f"https://divar.ir/v/sample/{AD_ID}", "title":"آگهی آزمایشی"},
            "links":[], "embedded_json":[], "html_snapshot":""}
    data.update(overrides)
    return data

class DivarJsonAdapterTests(unittest.TestCase):
    def test_anchor_text_with_redacted_href_requires_consent(self):
        data=snapshot(links=[{"text":"تماس تلفنی با ۰۹۱۲۳۴۵۶۷۸۹","href":"tel:[PHONE_REDACTED]"}])
        blocked=parse_divar_snapshot(data, expected_ad_id=AD_ID, now=NOW)
        self.assertEqual(blocked.contact_status,"consent_required")
        self.assertEqual(blocked.contacts,())
        allowed=parse_divar_snapshot(data, expected_ad_id=AD_ID, consent_grants=[grant()], now=NOW)
        self.assertEqual([x.value for x in allowed.contacts],[PHONE])
        self.assertEqual(allowed.contacts[0].source_path,"links[0].text")

    def test_tel_sms_are_deduplicated(self):
        data=snapshot(links=[{"text":"تماس","href":"tel:+98 912 345 6789"},
                             {"text":"پیامک","href":"sms:۰۹۱۲۳۴۵۶۷۸۹"}])
        result=parse_divar_snapshot(data,expected_ad_id=AD_ID,consent_grants=[grant()],now=NOW)
        self.assertEqual([x.value for x in result.contacts],[PHONE])

    def test_html_anchor_only_not_script_or_footer(self):
        markup = (
            '<a href="tel:[PHONE_REDACTED]">تماس ۰۹۱۲۳۴۵۶۷۸۹</a>'
            '<script>09120000000</script><footer>09121111111</footer>'
        )
        result = parse_divar_snapshot(
            snapshot(html_snapshot=markup), expected_ad_id=AD_ID,
            consent_grants=[grant()], now=NOW
        )
        self.assertEqual([x.value for x in result.contacts],[PHONE])

    def test_embedded_json_other_ad_rejected(self):
        other={"url":"https://divar.ir/v/other/waTsuobg","phone":"09120000000"}
        current={"url":f"https://divar.ir/v/current/{AD_ID}","phone":PHONE}
        result=parse_divar_snapshot(snapshot(embedded_json=[{"json":other},{"json":current}]),
                                    expected_ad_id=AD_ID,consent_grants=[grant()],now=NOW)
        self.assertEqual([x.value for x in result.contacts],[PHONE])
        self.assertEqual(result.rejected_embedded_json,1)

    def test_embedded_sibling_object_does_not_leak(self):
        items={"items":[{"url":f"https://divar.ir/v/a/{AD_ID}","phone":PHONE},
                        {"url":"https://divar.ir/v/b/otherid","phone":"09120000000"}]}
        result=parse_divar_snapshot(snapshot(embedded_json=[{"json":items}]),expected_ad_id=AD_ID,
                                    consent_grants=[grant()],now=NOW)
        self.assertEqual([x.value for x in result.contacts],[PHONE])

    def test_matching_parent_does_not_leak_nested_other_ad_contact(self):
        payload={"url":f"https://divar.ir/v/a/{AD_ID}","phone":PHONE,
                 "related":{"url":"https://divar.ir/v/b/otherid","phone":"09120000000"}}
        result=parse_divar_snapshot(snapshot(embedded_json=[{"json":payload}]),
                                    expected_ad_id=AD_ID,consent_grants=[grant()],now=NOW)
        self.assertEqual([x.value for x in result.contacts],[PHONE])

    def test_page_id_mismatch_rejected(self):
        with self.assertRaisesRegex(ValueError,"مطابقت"):
            parse_divar_snapshot(snapshot(page={"url":"https://divar.ir/v/x/another"}),
                                 expected_ad_id=AD_ID,consent_grants=[grant()],now=NOW)

    def test_group_consent_allowlist(self):
        group = grant(
            scope="advertiser", ad_id=None, advertiser_id="agent-1",
            allowed_ad_ids=frozenset({AD_ID})
        )
        data=snapshot(links=[{"text":PHONE,"href":"tel:[PHONE_REDACTED]"}])
        ok = parse_divar_snapshot(
            data, expected_ad_id=AD_ID, advertiser_id="agent-1",
            consent_grants=[group], now=NOW
        )
        no = parse_divar_snapshot(
            data, expected_ad_id=AD_ID, advertiser_id="agent-2",
            consent_grants=[group], now=NOW
        )
        self.assertEqual(ok.contact_status,"consented_contact")
        self.assertEqual(no.contact_status,"consent_required")

    def test_future_group_consent_is_explicit_and_advertiser_bound(self):
        group = grant(
            scope="advertiser", ad_id=None, advertiser_id="agent-1",
            include_future_ads=True
        )
        data=snapshot(links=[{"text":PHONE,"href":"tel:[PHONE_REDACTED]"}])
        ok = parse_divar_snapshot(
            data, expected_ad_id=AD_ID, advertiser_id="agent-1",
            consent_grants=[group], now=NOW
        )
        no = parse_divar_snapshot(
            data, expected_ad_id=AD_ID, advertiser_id="agent-2",
            consent_grants=[group], now=NOW
        )
        self.assertEqual(ok.contact_status,"consented_contact")
        self.assertEqual(no.contact_status,"consent_required")

    def test_revoked_and_expired_consent_fail_closed(self):
        data=snapshot(links=[{"text":PHONE,"href":"tel:[PHONE_REDACTED]"}])
        grants = (
            grant(revoked_at=NOW - timedelta(seconds=1)),
            grant(expires_at=NOW - timedelta(seconds=1)),
        )
        for item in grants:
            result=parse_divar_snapshot(data,expected_ad_id=AD_ID,consent_grants=[item],now=NOW)
            self.assertEqual(result.contacts,())
            self.assertEqual(result.contact_status,"consent_required")

    def test_phone_normalization_digits_and_international(self):
        self.assertEqual(normalize_iran_phone("۰۹۱۲۳۴۵۶۷۸۹"),(PHONE,"mobile"))
        self.assertEqual(normalize_iran_phone("٠٩١٢٣٤٥٦٧٨٩"),(PHONE,"mobile"))
        self.assertEqual(normalize_iran_phone("+98 912 345 6789"),(PHONE,"mobile"))

    def test_iranian_landline_shape(self):
        self.assertEqual(normalize_iran_phone("021-12345678"),("02112345678","landline"))

    def test_invalid_and_redacted_values_not_returned(self):
        data=snapshot(links=[{"text":"کد پیگیری ۱۲۳۴۵۶۷۸۹۰۱۲","href":"tel:[PHONE_REDACTED]"},
                             {"text":"تماس [PHONE_REDACTED]","href":"sms:[REDACTED]"}])
        result=parse_divar_snapshot(data,expected_ad_id=AD_ID,consent_grants=[grant()],now=NOW)
        self.assertEqual(result.contacts,())
        self.assertEqual(result.contact_status,"phone_unavailable")

    def test_consent_loader_requires_evidence_and_granted_at(self):
        loaded = load_consent_grants({"grants": [{
            "grant_id": "g1", "scope": "ad", "evidence_ref": "reviewed-1",
            "ad_id": AD_ID, "granted_at": "2026-12-23T09:00:00Z"
        }]})
        self.assertTrue(loaded[0].covers(AD_ID,None,NOW))
        with self.assertRaises(ValueError):
            load_consent_grants({"grants":[{"grant_id":"g2","scope":"ad","ad_id":AD_ID}]})

if __name__ == "__main__":
    unittest.main()
