import tempfile
import unittest
from pathlib import Path
from abenext_merchant.support import twilio_pilot as p,twilio_support as s,twilio_bot as b

C={"account_sid":"AC"+"a"*32,"auth_token":"b"*32,"phone_number_sid":"PN"+"c"*32,
   "business_number":"+12125550123","test_recipient":"+12125550124","test_user":"test@example.invalid",
   "public_origin":"https://example.invalid","whatsapp_sender":"+12125550123"}
M="merchant-test"
ACTOR=C["test_user"]


class BotTest(unittest.TestCase):
    def test_one_reply_and_review_queue(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            sent=[]
            def transport(c,channel,body):
                sent.append(body)
                return "accepted","SM"+str(len(sent))*32
            p.inbound(db,C,M,"whatsapp","SM"+"a"*32,"hello",100)
            self.assertEqual(b.run(db,C,M,ACTOR,transport,lambda:False,101)["status"],"disabled")
            self.assertEqual(b.run(db,C,M,ACTOR,transport,lambda:True,101)["status"],"accepted")
            self.assertEqual(b.run(db,C,M,ACTOR,transport,lambda:True,102)["status"],"idle")
            self.assertEqual(sent,[s.MENU])
            sid="SM"+"b"*32
            p.inbound(db,C,M,"whatsapp",sid,"2",103)
            self.assertEqual(b.run(db,C,M,ACTOR,transport,lambda:True,104)["status"],"accepted")
            self.assertEqual(sent,[s.MENU,s.CALLBACK])
            self.assertEqual(s.draft(db,C,M,sid,105)["subject"],"Customer requested a callback")
            self.assertEqual(s.queued_review(db,C,"other",105),{})
            p.inbound(db,C,M,"whatsapp","SM"+"c"*32,"STOP",106)
            self.assertEqual(s.queued_review(db,C,M,107),{})
            self.assertEqual(b.run(db,C,M,ACTOR,transport,lambda:True,107)["status"],"idle")

    def test_uncertain_and_stale(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            p.inbound(db,C,M,"whatsapp","SM"+"a"*32,"hello",100)
            self.assertEqual(b.claim(db,C,M,ACTOR,401)["status"],"stale")
            def bad(*args):
                raise RuntimeError("network")
            self.assertEqual(b.run(db,C,M,ACTOR,bad,lambda:True,101)["status"],"uncertain")
            p.inbound(db,C,M,"whatsapp","SM"+"b"*32,"hello",102)
            self.assertEqual(b.claim(db,C,M,ACTOR,103)["status"],"held")

    def test_rejected_previous_menu_not_valid(self):
        with tempfile.TemporaryDirectory() as tmp,p.store(Path(tmp)) as db:
            p.inbound(db,C,M,"whatsapp","SM"+"a"*32,"hello",100)
            p.claim_message(db,C,M,ACTOR,"whatsapp",s.MENU,"a"*32,101)
            p.finish_message(db,C,"a"*32,"rejected")
            p.inbound(db,C,M,"whatsapp","SM"+"b"*32,"2",102)
            self.assertEqual(s.suggestion(db,C,M,103),{})
