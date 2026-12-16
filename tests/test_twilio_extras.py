import tempfile
import unittest
from pathlib import Path
from abenext_merchant.support import twilio_pilot as p,twilio_extras as x

C={"account_sid":"AC"+"a"*32,"auth_token":"b"*32,"phone_number_sid":"PN"+"c"*32,
   "business_number":"+12125550123","test_recipient":"+12125550124","test_user":"test@example.invalid",
   "public_origin":"https://example.invalid"}
SID="CA"+"1"*32
MSG="SM"+"2"*32
MEDIA="ME"+"3"*32


class ExtrasTest(unittest.TestCase):
    def test_notes_and_recording_scope(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            p.claim_call(db,C,{"CallSid":SID},"M",C["test_user"],"Incoming",100)
            x.save_note(db,C,"M",C["test_user"],SID,"Test note",101)
            with self.assertRaises(ValueError):
                x.save_note(db,C,"Other",C["test_user"],SID,"wrong")
            with self.assertRaises(ValueError):
                x.claim_recording(db,C,"M",C["test_user"],SID,False)
            self.assertTrue(x.claim_recording(db,C,"M",C["test_user"],SID,True,102))
            self.assertFalse(x.claim_recording(db,C,"M",C["test_user"],SID,True,103))
            self.assertTrue(x.set_recording(db,C,SID,"starting","recording","RE"+"4"*32))
            self.assertFalse(x.set_recording(db,C,SID,"starting","rejected"))
            result=x.augment_history(db,C,"M",C["test_user"],{})
            self.assertEqual(result["calls"][0]["note"],"Test note")
            self.assertEqual(result["calls"][0]["recording"],"recording")
            self.assertEqual(x.augment_history(db,C,"Other",C["test_user"],{})["calls"],[])

    def test_media_exact_resource(self):
        url="https://api.twilio.com/2010-04-01/Accounts/"+C["account_sid"]+"/Messages/"+MSG+"/Media/"+MEDIA
        params={"MessageSid":MSG,"NumMedia":"1","MediaUrl0":url,"MediaContentType0":"application/pdf"}
        self.assertEqual(x.media_from_form(C,params),[(MEDIA,"application/pdf")])
        self.assertEqual(x.media_from_form(C,dict(params,MediaUrl0=url+"?unsafe=1")),[])
        self.assertEqual(x.media_from_form(C,dict(params,MediaUrl0=url.replace("api.twilio.com","evil.invalid"))),[])
        self.assertEqual(x.media_from_form(C,dict(params,MediaContentType0="text/html")),[])
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            p.inbound(db,C,"M","whatsapp",MSG,"",100)
            x.bind_media(db,C,MSG,x.media_from_form(C,params))
            self.assertEqual(x.media_path(db,C,"M","whatsapp",MSG,MEDIA),
                (C["account_sid"]+"/Messages/"+MSG+"/Media/"+MEDIA,"application/pdf"))
            with self.assertRaises(ValueError):
                x.media_path(db,C,"Other","whatsapp",MSG,MEDIA)
            with self.assertRaises(ValueError):
                x.media_path(db,C,"M","sms",MSG,MEDIA)
            self.assertEqual(len(x.attachments(db,C,"M","whatsapp")),1)
