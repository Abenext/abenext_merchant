import tempfile
import unittest
from pathlib import Path
from abenext_merchant.support import twilio_pilot as p,twilio_support as s,twilio_extras as x

C={"account_sid":"AC"+"a"*32,"auth_token":"b"*32,"phone_number_sid":"PN"+"c"*32,
   "business_number":"+12125550123","test_recipient":"+12125550124","test_user":"test@example.invalid",
   "public_origin":"https://example.invalid"}
SID="CA"+"1"*32
REC="RE"+"2"*32


class SupportTest(unittest.TestCase):
    def test_reviewed_menu(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            p.inbound(db,C,"M","whatsapp","SM"+"1"*32,"hello",100)
            self.assertEqual(s.suggestion(db,C,"M",101)["reply"],s.MENU)
            self.assertEqual(s.suggestion(db,C,"other",101),{})
            self.assertEqual(s.suggestion(db,C,"M",86500),{})
            p.claim_message(db,C,"M",C["test_user"],"whatsapp",s.MENU,"a"*32,102)
            p.finish_message(db,C,"a"*32,"accepted","SM"+"3"*32)
            self.assertEqual(s.suggestion(db,C,"M",103),{})
            sid="SM"+"4"*32
            p.inbound(db,C,"M","whatsapp",sid,"2",104)
            self.assertEqual(s.draft(db,C,"M",sid,105)["subject"],"Customer requested a callback")
            with self.assertRaises(ValueError):
                s.draft(db,C,"other",sid,105)
            p.inbound(db,C,"M","whatsapp","SM"+"5"*32,"STOP",106)
            self.assertEqual(s.suggestion(db,C,"M",107),{})

    def test_recording_scope_and_completion(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            p.claim_call(db,C,{"CallSid":SID},"M",C["test_user"],"Incoming",100)
            x.claim_recording(db,C,"M",C["test_user"],SID,True,101)
            x.set_recording(db,C,SID,"starting","recording",REC)
            result={"account_sid":C["account_sid"],"call_sid":SID,"sid":REC,"status":"completed"}
            def fetch(path,c):
                self.assertEqual(path,C["account_sid"]+"/Recordings/"+REC)
                return result
            with self.assertRaises(ValueError):
                x.recording_resource(db,C,"M",C["test_user"],SID,fetch)
            p.complete_call(db,C,SID,"completed",20)
            self.assertEqual(x.recording_resource(db,C,"M",C["test_user"],SID,fetch),C["account_sid"]+"/Recordings/"+REC)
            with self.assertRaises(ValueError):
                x.recording_resource(db,C,"other",C["test_user"],SID,fetch)
            result["call_sid"]="CA"+"9"*32
            with self.assertRaises(ValueError):
                x.recording_resource(db,C,"M",C["test_user"],SID,fetch)
