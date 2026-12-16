import json
import unittest

from abenext_merchant.support.twilio_pilot import callback
from abenext_merchant.support.twilio_preflight import inspect_routes

AC = "AC" + "a" * 32
PN = "PN" + "b" * 32
AP = "AP" + "d" * 32
C = dict(account_sid=AC, auth_token="c" * 32, phone_number_sid=PN,
         business_number="+12125550123", test_recipient="+12125550124",
         test_user="operator@example.invalid", public_origin="https://pilot.example.invalid",
         api_key_sid="SK" + "e" * 32, api_key_secret="f" * 32,
         twiml_app_sid=AP, whatsapp_sender="+12125550123")


class PreflightTest(unittest.TestCase):
    def fetcher(self, number_changes=None, app_changes=None):
        number = dict(sid=PN, account_sid=AC, phone_number=C["business_number"],
                      capabilities={"voice": True, "sms": True},
                      voice_url=callback(C, "voice"), voice_method="POST",
                      sms_url=callback(C, "message"), sms_method="POST")
        app = dict(sid=AP, account_sid=AC, voice_url=callback(C, "voice"),
                   voice_method="POST")
        number.update(number_changes or {})
        app.update(app_changes or {})
        def fetch(path, cfg):
            return {AC: dict(sid=AC, status="active"),
                    AC + "/IncomingPhoneNumbers/" + PN: number,
                    AC + "/Applications/" + AP: app}[path]
        return fetch

    def test_unconfigured_never_contacts_provider(self):
        r = inspect_routes({}, lambda *_: self.fail("Unexpected provider request"))
        self.assertFalse(r["configured"])
        self.assertFalse(r["incoming_voice_route_verified"])

    def test_exact_direct_routes(self):
        r = inspect_routes(C, self.fetcher())
        for key in ("number_verified", "voice_app_route_verified",
                    "incoming_voice_route_verified", "incoming_sms_route_verified"):
            self.assertTrue(r[key], key)
        self.assertFalse(r["whatsapp_route_verified"])
        self.assertFalse(r["live_delivery_verified"])
        self.assertFalse(r["live_enabled"])
        for secret in (C["auth_token"], C["api_key_secret"], C["business_number"], C["test_user"]):
            self.assertNotIn(secret, json.dumps(r))

    def test_route_overrides_fail_closed(self):
        r = inspect_routes(C, self.fetcher(
            {"trunk_sid": "TK" + "a" * 32, "sms_application_sid": AP}))
        self.assertTrue(r["voice_app_route_verified"])
        self.assertFalse(r["incoming_voice_route_verified"])
        self.assertFalse(r["incoming_sms_route_verified"])

    def test_app_routing_and_wrong_method(self):
        r = inspect_routes(C, self.fetcher({"voice_application_sid": AP, "voice_url": ""}))
        self.assertTrue(r["incoming_voice_route_verified"])
        r = inspect_routes(C, self.fetcher({"voice_application_sid": AP}, {"voice_method": "GET"}))
        self.assertFalse(r["voice_app_route_verified"])
        self.assertFalse(r["incoming_voice_route_verified"])

    def test_wrong_ownership_or_wrong_url(self):
        r = inspect_routes(C, self.fetcher({"account_sid": "AC" + "0" * 32}))
        self.assertFalse(r["number_verified"])
        self.assertFalse(r["incoming_sms_route_verified"])
        r = inspect_routes(C, self.fetcher({"sms_url": callback(C, "message") + "/"},
                                         {"account_sid": "AC" + "0" * 32}))
        self.assertFalse(r["incoming_sms_route_verified"])
        self.assertFalse(r["voice_app_route_verified"])

    def test_provider_failure_is_sanitized(self):
        fetch = self.fetcher()
        def broken(path, cfg):
            if "/Applications/" in path:
                raise RuntimeError(C["auth_token"])
            return fetch(path, cfg)
        r = inspect_routes(C, broken)
        self.assertEqual(r["routing_error"], "provider_route_unavailable_or_invalid")
        self.assertNotIn(C["auth_token"], json.dumps(r))
        self.assertFalse(r["voice_app_route_verified"])
