import tempfile
import unittest
from abenext_merchant.support.inbox import open_store,store_events
from abenext_merchant.support.executor import claim,mark,pending,has_newer_stop
from abenext_merchant.support.automation import stage,acknowledge,decide


class ExecutorTest(unittest.TestCase):
    def test_claim_is_persistent_and_not_retried(self):
        with tempfile.TemporaryDirectory() as root:
            db=open_store(root)
            store_events(db,[{"key":"k","type":"message","data":{}}])
            self.assertEqual(pending(db,10),[("k",)])
            self.assertTrue(claim(db,"k",100))
            mark(db,"k","uncertain")
            db.close()
            db=open_store(root)
            self.assertFalse(claim(db,"k",101))
            self.assertEqual(pending(db,10),[])
            db.close()

    def test_pending_stop_blocks_older_reply(self):
        with tempfile.TemporaryDirectory() as root:
            db=open_store(root)
            event={"merchant":"M","phone_id":"123","sender":"923001234567","timestamp":100,"body":"hi"}
            stop=dict(event,timestamp=101,body="STOP")
            store_events(db,[{"key":"a","type":"message","data":event},
                             {"key":"b","type":"message","data":stop}])
            self.assertTrue(has_newer_stop(db,event))
            db.close()

    def test_reopt_in_confirmed(self):
        with tempfile.TemporaryDirectory() as root:
            db=open_store(root)
            event={"merchant":"M","phone_id":"123","sender":"923001234567","timestamp":100,"kind":"text"}
            stage(db,"stop",dict(event,body="stop"),100)
            plan=stage(db,"start",dict(event,body="start"),101)
            self.assertTrue(plan["reopt_in"])
            acknowledge(db,"start",confirmed=True,now=101)
            self.assertEqual(stage(db,"issue",dict(event,body="1"),102)["next_state"],"awaiting_issue")
            db.close()
