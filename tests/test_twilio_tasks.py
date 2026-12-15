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


    def test_guard_requires_server_context_and_verified_evidence(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            self.prepare(db)
            info=t.claim(db,C,M,SID,103)
            issue,comm=t.names(C,SID)
            self.assertEqual(t.task_links(db,C,M),[{"subject":info["subject"],"state":"creating"}])
            self.assertEqual(t.task_links(db,C,"other"),[])
            incoming={"communication_medium":"Chat","sent_or_received":"Received","reference_doctype":"Issue",
                "reference_name":issue,"phone_no":C["test_recipient"],"message_id":SID}
            f=SimpleNamespace(session=SimpleNamespace(user="Administrator"),
                flags={"in_safe_exec":1,"merchant_twilio_verified_event":{"issue":issue,"communication":comm,
                       "merchant":M,"request_type":"Issue","message_id":SID}},
                conf={"merchant_twilio_"+k+"_enabled":1 for k in ("whatsapp","support_menu","bot","tasks")},
                db=SimpleNamespace(exists=lambda dt,*a:dt=="Issue",get_value=lambda *a,**k:incoming))
            api=SimpleNamespace(config=lambda:C,binding=lambda *a:M,private=lambda:tmp)
            import abenext_merchant.support as package
            with patch.object(package,"twilio_api",api,create=True), \
                    patch.dict(sys.modules,{"abenext_merchant.support.twilio_api":api}), \
                    patch.object(t,"_assignee",return_value=A),patch.object(t.time,"time",return_value=103):
                self.assertTrue(t.allowed(f,issue,comm,M,"Issue",A))
                f.flags["in_safe_exec"]=0
                self.assertFalse(t.allowed(f,issue,comm,M,"Issue",A))
                f.flags["in_safe_exec"]=1
                incoming["message_id"]="wrong"
                self.assertFalse(t.allowed(f,issue,comm,M,"Issue",A))
                incoming["message_id"]=SID
                f.conf["merchant_twilio_tasks_enabled"]=0
                self.assertFalse(t.allowed(f,issue,comm,M,"Issue",A))
