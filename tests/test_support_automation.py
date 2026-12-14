import tempfile
import unittest
from abenext_merchant.support.inbox import open_store
from abenext_merchant.support.automation import decide, stage, acknowledge
from abenext_merchant.support.notifications import task_notice, rating_value
from abenext_merchant.support.media import metadata, label


class AutomationTest(unittest.TestCase):
    def event(self,body):
        return {"merchant":"M1","phone_id":"123","sender":"923001234567","timestamp":1000,
                "kind":"text","body":body}

    def test_staged_state_and_confirmation(self):
        with tempfile.TemporaryDirectory() as root:
            db=open_store(root)
            e=self.event("hi")
            self.assertEqual(stage(db,"one",e,1001)["action"],"reply")
            self.assertEqual(stage(db,"one",e,1001)["action"],"reply")
            self.assertEqual(stage(db,"two",self.event("1"),1001)["action"],"review")
            self.assertTrue(acknowledge(db,"one",confirmed=True,now=1001))
            self.assertFalse(acknowledge(db,"one",confirmed=True,now=1001))
            self.assertEqual(stage(db,"three",self.event("1"),1002)["next_state"],"awaiting_issue")
            acknowledge(db,"three",confirmed=True,now=1002)
            self.assertEqual(stage(db,"four",self.event("POS broken"),1003)["action"],"task")
            with self.assertRaises(ValueError):
                acknowledge(db,"four",confirmed=True,now=1003)
            acknowledge(db,"four",confirmed=True,task="MFT-1",now=1003)
            self.assertEqual(stage(db,"five",self.event("thanks"),1004)["action"],"review")
            db.close()

    def test_opt_out_and_stale(self):
        self.assertEqual(decide(self.event("STOP"),{},1001)["action"],"stop")
        self.assertEqual(decide(self.event("hi"),{"mode":"opted_out"},1001)["action"],"ignore")
        self.assertEqual(decide(self.event("start"),{"mode":"opted_out"},1001)["action"],"reply")
        self.assertEqual(decide(self.event("hi"),{},90000)["action"],"review")

    def test_notification_and_rating(self):
        task={"name":"MFT-1","master_data":"M1","support_channel":"WhatsApp","status":"Completed",
              "source_issue":"I1","source_communication":"C1","rating_message":"R1"}
        self.assertIsNone(task_notice(task,"In Progress",verified=True,enabled=True))
        self.assertEqual(task_notice(task,"In Progress",verified=True,enabled=True,consented=True)["event"],"completed_rating")
        self.assertIsNone(rating_value(task,{"body":"5","merchant":"M1","reply_to":"wrong"},verified=True,enabled=True))
        self.assertEqual(rating_value(task,{"body":"5","merchant":"M1","reply_to":"R1"},verified=True,enabled=True),5)

    def test_media(self):
        m=metadata({"type":"audio","audio":{"id":"123","voice":True}})
        self.assertEqual(label(m["kind"],m["voice"]),"Voice note")
        self.assertIsNone(metadata({"type":"image","image":{"id":"https://untrusted"}}))
