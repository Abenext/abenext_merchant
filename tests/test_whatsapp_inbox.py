import hashlib
import hmac
import json
import tempfile
import unittest

from abenext_merchant.support.inbox import signed_events, open_store, store_events, receipt_state
from abenext_merchant.support.bot import next_action
from abenext_merchant.support.routing import Merchant


def fixture():
    raw = json.dumps({"object":"whatsapp_business_account","entry":[{"changes":[{
        "field":"messages","value":{"metadata":{"phone_number_id":"123"},
        "messages":[{"id":"m1","from":"923001234567","type":"text","text":{"body":"Hi"}}],
        "statuses":[{"id":"out1","status":"read","timestamp":"100","recipient_id":"923001234567"}]}}]}]}).encode()
    signature = "sha256=" + hmac.new(b"test", raw, hashlib.sha256).hexdigest()
    return raw, signature


class InboxTest(unittest.TestCase):
    def test_signed_messages_and_statuses(self):
        raw, signature = fixture()
        events = signed_events(raw, signature, "test", "123")
        self.assertEqual([e["type"] for e in events], ["message","status"])
        self.assertEqual(events[1]["data"]["status"],"read")
        with self.assertRaises(ValueError):
            signed_events(raw, signature, "wrong", "123")

    def test_persistent_retry(self):
        raw, signature = fixture()
        events = signed_events(raw, signature, "test", "123")
        with tempfile.TemporaryDirectory() as root:
            db = open_store(root)
            self.assertEqual(store_events(db, events)["inserted"],2)
            db.close()
            db = open_store(root)
            self.assertEqual(store_events(db, events)["duplicates"],2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM events").fetchone()[0],2)
            db.close()

    def test_receipt_not_regressed(self):
        self.assertEqual(receipt_state([{"status":"read","timestamp":100},
                                        {"status":"sent","timestamp":101}]),"read")
        self.assertEqual(receipt_state([{"status":"sent","timestamp":100},
                                        {"status":"failed","timestamp":101}]),"failed")

    def test_customer_bot(self):
        merchants=[Merchant("M","1","923001234567")]
        flags=dict(authenticated=True,enabled=True,assignee="agent")
        event={"selection":"merchant_issue","sender":"923001234567","source_id":"m1"}
        self.assertEqual(next_action(event,"menu",merchants,**flags)["next_state"],"awaiting_issue")
        event={"kind":"text","body":"POS broken","sender":"923001234567","source_id":"m2"}
        plan=next_action(event,"awaiting_issue",merchants,**flags)
        self.assertEqual(plan["action"],"create_task")
        self.assertEqual(plan["task"]["support_channel"],"WhatsApp")
        self.assertEqual(next_action(event,"awaiting_issue",merchants,enabled=True)["action"],"manual_review")
