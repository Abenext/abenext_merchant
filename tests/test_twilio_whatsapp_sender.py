import unittest
from abenext_merchant.support.twilio_whatsapp_sender import inspect

ACCOUNT = "AC" + "a" * 32
SENDER = "XE" + "b" * 32
NUMBER = "+15555550100"
PROVIDER = {"account_sid": ACCOUNT, "auth_token": "c" * 32}

class WhatsAppSenderTest(unittest.TestCase):
    def check(self, **changes):
        row = {"sid": SENDER, "sender_id": "whatsapp:" + NUMBER, "status": "ONLINE",
               "configuration": {"voice_application_sid": "AP" + "d" * 32}}
        row.update(changes)
        return inspect(PROVIDER, NUMBER, SENDER, lambda *_: row)

    def test_online(self):
        self.assertTrue(self.check()["verified"])
        self.assertTrue(self.check()["voice_application_configured"])

    def test_pending(self):
        self.assertFalse(self.check(status="PENDING_VERIFICATION")["verified"])

    def test_wrong_number(self):
        self.assertEqual(self.check(sender_id="whatsapp:+15555550101")["status"], "SENDER_MISMATCH")

    def test_wrong_account(self):
        self.assertFalse(self.check(account_sid="AC" + "e" * 32)["verified"])

    def test_wrong_sid(self):
        self.assertFalse(self.check(sid="XE" + "e" * 32)["verified"])

    def test_invalid_sid(self):
        self.assertEqual(inspect(PROVIDER, NUMBER, "../", lambda *_: self.fail("network lookup"))["status"], "NOT_CONFIGURED")

    def test_failed_lookup(self):
        def failed(*args):
            raise RuntimeError("private data")
        self.assertEqual(inspect(PROVIDER, NUMBER, SENDER, failed)["status"], "PROVIDER_LOOKUP_FAILED")
