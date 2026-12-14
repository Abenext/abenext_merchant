import tempfile
import unittest
from pathlib import Path
from abenext_merchant.support import twilio_pilot as p

C={"account_sid":"AC"+"a"*32,"auth_token":"b"*32,"phone_number_sid":"PN"+"c"*32,
   "business_number":"+12125550123","test_recipient":"+12125550124","test_user":"test@example.invalid",
   "public_origin":"https://example.invalid","api_key_sid":"SK"+"d"*32,"api_key_secret":"e"*32,
   "twiml_app_sid":"AP"+"f"*32,"whatsapp_sender":"+12125550123"}


class PilotTest(unittest.TestCase):
    def test_configuration(self):
        self.assertTrue(p.configured(C,"voice"))
        self.assertTrue(p.configured(C,"whatsapp"))
        self.assertFalse(p.configured(dict(C,whatsapp_sender="+12125550125"),"whatsapp"))
        self.assertFalse(p.configured(dict(C,test_recipient=C["business_number"]),"voice"))
        self.assertFalse(p.configured(dict(C,public_origin="https://evil.invalid/path"),"voice"))
        self.assertNotIn(C["auth_token"],p.voice_xml(C,"Outgoing",C["test_user"]))
        self.assertIn(C["test_recipient"],p.voice_xml(C,"Outgoing",C["test_user"]))
        self.assertIn("Reject",p.voice_xml())

    def test_ticket_once_and_terminal(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            ticket=p.issue_ticket(db,C,"M",C["test_user"],100)
            params={"CallSid":"CA"+"1"*32,"Ticket":ticket}
            self.assertTrue(p.claim_call(db,C,params,"M",C["test_user"],"Outgoing",101))
            self.assertFalse(p.claim_call(db,C,params,"M",C["test_user"],"Outgoing",101))
            self.assertFalse(p.claim_call(db,C,{"CallSid":"CA"+"2"*32},"M",C["test_user"],"Incoming",101))
            self.assertTrue(p.complete_call(db,C,params["CallSid"],"completed","20"))
            self.assertFalse(p.claim_call(db,C,dict(params,CallSid="CA"+"3"*32),"M",C["test_user"],"Outgoing",102))
            self.assertTrue(p.claim_call(db,C,{"CallSid":"CA"+"4"*32},"M",C["test_user"],"Incoming",102))

    def test_message_window_optout_idempotency_and_uncertain(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            self.assertFalse(p.can_send(db,C,"M","whatsapp",100))
            self.assertTrue(p.inbound(db,C,"M","whatsapp","SM"+"1"*32,"Hello",100))
            self.assertFalse(p.inbound(db,C,"M","whatsapp","SM"+"1"*32,"Hello",200))
            self.assertFalse(p.can_send(db,C,"M","sms",101))
            self.assertFalse(p.can_send(db,C,"M","whatsapp",86500))
            self.assertTrue(p.can_send(db,C,"M","whatsapp",101))
            req="a"*32
            self.assertEqual(p.claim_message(db,C,"M",C["test_user"],"whatsapp","Hi",req,101),(True,"sending"))
            self.assertEqual(p.claim_message(db,C,"M",C["test_user"],"whatsapp","Hi",req,101),(False,"sending"))
            p.finish_message(db,C,req,"uncertain")
            self.assertEqual(p.claim_message(db,C,"M",C["test_user"],"whatsapp","Hi again","b"*32,101),(False,"held"))
            p.inbound(db,C,"M","whatsapp","SM"+"2"*32,"STOP",102)
            self.assertFalse(p.can_send(db,C,"M","whatsapp",103))
            p.inbound(db,C,"M","whatsapp","SM"+"3"*32,"START",104)
            self.assertTrue(p.can_send(db,C,"M","whatsapp",105))

    def test_receipt_and_scope(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            p.inbound(db,C,"M","sms","SM"+"1"*32,"Hi",100)
            p.claim_message(db,C,"M",C["test_user"],"sms","Reply","a"*32,101)
            p.finish_message(db,C,"a"*32,"accepted","SM"+"2"*32)
            self.assertTrue(p.receipt(db,C,"SM"+"2"*32,"sms","delivered"))
            self.assertFalse(p.receipt(db,C,"SM"+"2"*32,"sms","sent"))
            self.assertEqual(p.history(db,C,"M","sms")["messages"][-1]["status"],"delivered")
            self.assertEqual(p.history(db,C,"other","sms")["messages"],[])
