import tempfile
import time
import unittest
from abenext_merchant.support.inbox import open_store,store_events
from abenext_merchant.support.chat_store import opted_out,claim_send,finish_send
from abenext_merchant.support.lifecycle import reserve_notice,rating_target,notice_kind
from abenext_merchant.support.routing import event_key


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.db=open_store(self.directory.name)
        self.now=int(time.time())
        self.sender="923001234567"
        self.event={"merchant":"M","phone_id":"123","sender":self.sender,"kind":"text",
                    "timestamp":self.now,"body":"5","reply_to":"provider-1"}

    def tearDown(self):
        self.db.close()
        self.directory.cleanup()

    def test_notice_idempotency_and_rating_binding(self):
        key,request=reserve_notice(self.db,"T","origin","completed_rating",self.now)
        self.assertEqual((key,request),reserve_notice(self.db,"T","origin","completed_rating",self.now))
        self.assertEqual(rating_target(self.db,self.event),None)
        self.assertTrue(claim_send(self.db,request,"M","123",self.sender,"bot","notice",self.now)[0])
        finish_send(self.db,request,"accepted","provider-1")
        self.assertEqual(rating_target(self.db,self.event),("T","origin",5))
        for changes in ({"merchant":"X"},{"sender":"923001234568"},{"phone_id":"456"},{"reply_to":"other"},{"body":"6"}):
            self.assertIsNone(rating_target(self.db,dict(self.event,**changes)))

    def test_opt_out(self):
        store_events(self.db,[{"key":"stop","type":"message","data":dict(self.event,body="STOP",timestamp=self.now-1)}])
        self.assertTrue(opted_out(self.db,"M","123",self.sender))
        store_events(self.db,[{"key":"start","type":"message","data":dict(self.event,body="START")}])
        self.assertFalse(opted_out(self.db,"M","123",self.sender))

    def test_status(self):
        self.assertIsNone(notice_kind("Open"))
        self.assertEqual(notice_kind("Completed"),"completed_rating")
