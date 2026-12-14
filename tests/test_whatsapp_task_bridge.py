import json
import tempfile
import unittest
from abenext_merchant.support.inbox import open_store, store_events
from abenext_merchant.support.routing import Merchant, event_key
from abenext_merchant.support.task_bridge import record_names, read_event, task_plan


class BridgeTest(unittest.TestCase):
    def test_event_identity_and_retry_names(self):
        key=event_key("WhatsApp","123","message-1")
        event={"source_id":"message-1","idempotency_key":key,"sender":"923001234567","kind":"text","body":"POS problem"}
        with tempfile.TemporaryDirectory() as directory:
            db=open_store(directory)
            store_events(db,[{"key":key,"type":"message","data":event}])
            self.assertEqual(read_event(db,key,"123"),event)
            with self.assertRaises(ValueError):
                read_event(db,key,"wrong")
            self.assertEqual(record_names(key),("WA-I-"+key,"WA-C-"+key))
            db.close()

    def test_reviewed_task_plan(self):
        event={"source_id":"message-1","sender":"923001234567","kind":"text","body":"POS problem"}
        merchant=Merchant("M1","100","923001234567")
        plan=task_plan(event,[merchant],"agent")
        self.assertEqual(plan["task"]["support_channel"],"WhatsApp")
        self.assertEqual(plan["task"]["master_data"],"M1")
        self.assertEqual(task_plan(event,[merchant,Merchant("M2","101",merchant.contact)],"agent")["action"],"manual_review")
        self.assertEqual(task_plan(event,[merchant],None)["action"],"manual_review")

    def test_invalid_identity(self):
        with self.assertRaises(ValueError):
            record_names("../invalid")
