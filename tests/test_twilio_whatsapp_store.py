import tempfile
import unittest
from pathlib import Path
from abenext_merchant.support import twilio_whatsapp_store as p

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


    def test_replay_and_reconciliation(self):
        from email.utils import formatdate
        sid="CA"+"1"*32
        params={"CallSid":sid}
        record={"sid":sid,"account_sid":C["account_sid"],"status":"ringing",
            "date_created":formatdate(100,usegmt=True),"from":C["test_recipient"],"to":C["business_number"]}
        def fetch(path,c):
            self.assertEqual(path,C["account_sid"]+"/Calls/"+sid)
            return record
        self.assertTrue(p.verified_call(C,params,"Incoming",fetch,101))
        self.assertFalse(p.verified_call(C,params,"Incoming",fetch,221))
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            self.assertTrue(p.claim_call(db,C,params,"M",C["test_user"],"Incoming",101))
            self.assertEqual(p.reconcile_calls(db,C,fetch,200)["checked"],0)
            self.assertEqual(p.reconcile_calls(db,C,fetch,500)["held"],1)
            record["status"]="completed"
            self.assertEqual(p.reconcile_calls(db,C,fetch,500)["released"],1)
            self.assertFalse(p.verified_call(C,params,"Incoming",fetch,101))

    def test_official_sdk_token_and_signature(self):
        try:
            from twilio.request_validator import RequestValidator
            from werkzeug.datastructures import MultiDict
            import jwt
        except ImportError:
            self.skipTest("Twilio runtime is installed in CI and on configured benches")
        form=MultiDict({"AccountSid":C["account_sid"],"From":C["test_recipient"],"To":C["business_number"]})
        sig=RequestValidator(C["auth_token"]).compute_signature(p.callback(C,"voice"),form)
        self.assertTrue(p.validate_form(C,"voice",form,sig))
        self.assertFalse(p.validate_form(C,"message",form,sig))
        form.add("From","+12125550125")
        self.assertFalse(p.validate_form(C,"voice",form,sig))
        import time
        before=int(time.time())
        token=p.make_voice_token(C,C["test_user"])
        after=int(time.time())
        claims=jwt.decode(token,C["api_key_secret"],algorithms=["HS256"])
        self.assertEqual(claims["iss"],C["api_key_sid"])
        self.assertEqual(claims["sub"],C["account_sid"])
        self.assertEqual(claims["grants"]["identity"],p.identity(C["account_sid"],C["test_user"]))
        self.assertEqual(claims["grants"]["voice"]["outgoing"]["application_sid"],C["twiml_app_sid"])
        self.assertTrue(claims["grants"]["voice"]["incoming"]["allow"])
        self.assertGreaterEqual(claims["exp"],before+300)
        self.assertLessEqual(claims["exp"],after+300)
