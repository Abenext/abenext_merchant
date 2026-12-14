import hashlib
import hmac
import json
import unittest

from abenext_merchant.support.routing import Merchant, contact_key, plan_intake, plan_update, plan_rating
from abenext_merchant.support.whatsapp import parse_webhook, verify_challenge


class SupportChannelsTest(unittest.TestCase):
    def test_email_match_and_idempotency_plan(self):
        kwargs = dict(authenticated=True, enabled=True, assignee="agent", body="Issue")
        merchants = [Merchant("M1", "100", "test@example.invalid")]
        a = plan_intake("Email", " TEST@example.invalid ", "issue-1", merchants, **kwargs)
        b = plan_intake("Email", "test@example.invalid", "issue-1", merchants, **kwargs)
        self.assertEqual(a["action"], "create_task")
        self.assertEqual(a["idempotency_key"], b["idempotency_key"])
        self.assertEqual(a["task"]["status"], "Open")

    def test_fail_closed_and_ambiguous(self):
        merchants = [Merchant("M1", "1", "test@example.invalid")] * 2
        self.assertEqual(plan_intake("Email", "test@example.invalid", "1", merchants)["action"], "disabled")
        self.assertEqual(plan_intake("Email", "test@example.invalid", "1", merchants, enabled=True)["reason"], "unverified_source")
        self.assertEqual(plan_intake("Email", "test@example.invalid", "1", merchants, enabled=True, authenticated=True)["reason"], "merchant_match")

    def test_phone_and_callback(self):
        self.assertEqual(contact_key("WhatsApp", "03001234567"), "")
        a = plan_intake("WhatsApp", "+92 300 1234567", "1",
                        [Merchant("M", "1", "923001234567")], enabled=True,
                        authenticated=True, assignee="agent", request_type="Talk to Support")
        self.assertEqual(a["task"]["support_request_type"], "Talk to Support")

    def test_update_gates(self):
        flags = dict(enabled=True, consented=True, contact_verified=True, source_verified=True)
        self.assertIsNone(plan_update("Email", "T", "Open", "In Progress"))
        self.assertIsNone(plan_update("Email", "T", "Open", "Open", **flags))
        a = plan_update("Email", "T", "Open", "Completed", **flags)
        b = plan_update("Email", "T", "In Progress", "Completed", **flags)
        self.assertEqual(a["idempotency_key"], b["idempotency_key"])
        self.assertEqual(a["event"], "completed_rating")

    def test_rating(self):
        flags = dict(completed=True, sender_verified=True, thread_verified=True, enabled=True)
        self.assertEqual(plan_rating("5", **flags), 5)
        self.assertIsNone(plan_rating("6", **flags))
        self.assertIsNone(plan_rating("5", already_rated=True, **flags))
        self.assertIsNone(plan_rating("5"))

    def test_challenge(self):
        self.assertEqual(verify_challenge("subscribe", "token", "123", "token"), "123")
        with self.assertRaises(ValueError):
            verify_challenge("subscribe", "wrong", "123", "token")

    def test_signed_webhook(self):
        message = {"id": "message-1", "from": "923001234567", "type": "interactive",
                   "interactive": {"type": "button_reply", "button_reply": {"id": "merchant_support"}}}
        raw = json.dumps({"object": "whatsapp_business_account", "entry": [{"changes": [{
            "field": "messages", "value": {"metadata": {"phone_number_id": "123"},
            "messages": [message, message]}}]}]}).encode()
        signature = "sha256=" + hmac.new(b"secret", raw, hashlib.sha256).hexdigest()
        events = parse_webhook(raw, signature, "secret", "123")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["action"], "callback_request")
        with self.assertRaises(ValueError):
            parse_webhook(raw, signature, "wrong", "123")
        with self.assertRaises(ValueError):
            parse_webhook(raw, signature, "secret", "456")
        with self.assertRaises(ValueError):
            parse_webhook(raw + b" ", signature, "secret", "123")
