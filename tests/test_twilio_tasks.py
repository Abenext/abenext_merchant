import tempfile
import unittest
from pathlib import Path
from abenext_merchant.support import twilio_pilot as p,twilio_support as s,twilio_tasks as t

C={"account_sid":"AC"+"a"*32,"auth_token":"b"*32,"phone_number_sid":"PN"+"c"*32,
   "business_number":"+12125550123","test_recipient":"+12125550124","test_user":"test@example.invalid",
   "public_origin":"https://example.invalid","whatsapp_sender":"+12125550123"}
M="M"
A=C["test_user"]
SID="SM"+"3"*32

class TaskTest(unittest.TestCase):
    def prepare(self,db):
        p.inbound(db,C,M,"whatsapp","SM"+"1"*32,"1",100)
        p.claim_message(db,C,M,A,"whatsapp",s.ASK,"a"*32,101)
        p.finish_message(db,C,"a"*32,"accepted","SM"+"2"*32)
        p.inbound(db,C,M,"whatsapp",SID,"Test issue",102)
        s.initialize_queue(db)
        with db:
            s.queue_review(db,C,M,s.suggestion(db,C,M,103),103)

    def test_claim_scope_and_no_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            self.prepare(db)
            self.assertIsNone(t.claim(db,C,"other",SID,103))
            self.assertIsNone(t.claim(db,C,M,SID,403))
            self.assertEqual(t.claim(db,C,M,SID,103)["request_type"],"Issue")
            self.assertIsNone(t.claim(db,C,M,SID,104))
            t.finish(db,C,SID,"created","TASK-1")
            self.assertIsNone(t.claim(db,C,M,SID,105))
            self.assertTrue(t.names(C,SID)[0].startswith("TW-I-"))

    def test_stop_and_notice_once(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            self.prepare(db)
            t.claim(db,C,M,SID,103)
            t.finish(db,C,SID,"created","TASK-1")
            sent=[]
            def transport(c,ch,body):
                sent.append(body)
                return "accepted","SM"+str(len(sent)+4)*32
            def lookup(task,sid):
                self.assertEqual((task,sid),("TASK-1",SID))
                return "Open"
            self.assertEqual(t.notices(db,C,M,A,lookup,transport,lambda:False,104),"disabled")
            self.assertEqual(t.notices(db,C,M,A,lookup,transport,lambda:True,104),"accepted")
            self.assertEqual(t.notices(db,C,M,A,lookup,transport,lambda:True,105),"idle")
            self.assertEqual(sent,[t.NOTICE["Open"]])
            p.inbound(db,C,M,"whatsapp","SM"+"9"*32,"STOP",106)
            self.assertEqual(t.notices(db,C,M,A,lambda *_:"Completed",transport,lambda:True,107),"blocked")
            self.assertEqual(len(sent),1)

    def test_unverified_queue_rejected(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            p.inbound(db,C,M,"whatsapp",SID,"test",100)
            s.initialize_queue(db)
            with db:
                s.queue_review(db,C,M,{"message_id":SID,"task_subject":"Customer reported an issue"},101)
            self.assertIsNone(t.claim(db,C,M,SID,102))
