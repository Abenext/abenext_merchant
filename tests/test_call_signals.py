import tempfile
import unittest
from abenext_merchant.support.inbox import open_store
from abenext_merchant.support.call_signals import audio_sdp,claim,result,normalize,store,view
from abenext_merchant.support.calling import interpret

SDP="v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=rtpmap:111 opus/48000/2\r\na=fingerprint:sha-256 AB:CD\r\na=ice-ufrag:a\r\na=ice-pwd:b\r\n"
PHONE="123"
NUMBER="923001234567"
PROVIDER="wacid.example"
KEY="a"*32


class CallSignalsTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=open_store(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.db.close)

    def test_sdp_and_duplicate(self):
        self.assertTrue(audio_sdp(SDP))
        self.assertFalse(audio_sdp(SDP+"m=video 9 UDP/TLS/RTP/SAVPF 96\r\n"))
        self.assertEqual(claim(self.db,KEY,"M",PHONE,NUMBER,"agent",SDP,100),(True,"starting"))
        self.assertEqual(claim(self.db,KEY,"M",PHONE,NUMBER,"agent",SDP,100),(False,"starting"))
        with self.assertRaises(ValueError):
            claim(self.db,"b"*32,"M",PHONE,NUMBER,"agent",SDP,101)
        with self.assertRaises(ValueError):
            claim(self.db,KEY,"M2",PHONE,NUMBER,"agent",SDP,100)

    def test_three_users_and_slot_release(self):
        for i in range(3):
            self.assertTrue(claim(self.db,str(i)*32,"M",PHONE,NUMBER,str(i),SDP,100)[0])
        with self.assertRaises(ValueError):
            claim(self.db,"3"*32,"M",PHONE,NUMBER,"3",SDP,101)
        result(self.db,"1"*32,"ended")
        self.assertTrue(claim(self.db,"3"*32,"M",PHONE,NUMBER,"3",SDP,102)[0])
        self.assertEqual(view(self.db,"0"*32,"0",102)["state"],"starting")
        self.assertEqual(view(self.db,"2"*32,"2",102)["state"],"starting")

    def payload(self,event):
        return {"entry":[{"changes":[{"field":"calls","value":{"metadata":{"phone_number_id":PHONE},
            "calls":[dict({"id":PROVIDER,"direction":"BUSINESS_INITIATED","from":NUMBER,
                          "timestamp":"101","biz_opaque_callback_data":KEY},**event)]}}]}]}

    def test_early_answer_and_terminal_state(self):
        claim(self.db,KEY,"M",PHONE,NUMBER,"agent",SDP,100)
        signals=normalize(self.payload({"event":"connect","session":{"sdp_type":"answer","sdp":SDP}}),PHONE)
        self.assertEqual(len(signals),1)
        store(self.db,signals,101)
        result(self.db,KEY,"requested",PROVIDER)
        self.assertEqual(view(self.db,KEY,"agent",102)["answer"],SDP)
        self.assertIsNone(view(self.db,KEY,"other",102))
        self.assertIsNone(view(self.db,KEY,"agent",300)["answer"])
        store(self.db,normalize(self.payload({"event":"terminate","timestamp":"103"}),PHONE),103)
        self.assertEqual(view(self.db,KEY,"agent",104)["state"],"ended")
        self.assertIsNone(view(self.db,KEY,"agent",104)["answer"])
        self.assertTrue(claim(self.db,"b"*32,"M",PHONE,NUMBER,"agent",SDP,105)[0])

    def test_wrong_direction_and_phone(self):
        self.assertEqual(normalize(self.payload({"event":"terminate","direction":"USER_INITIATED"}),PHONE),[])
        self.assertEqual(normalize(self.payload({"event":"terminate"}),"999"),[])

    def test_provider_permission_malformed(self):
        self.assertFalse(interpret({"permission":"bad"})["available"])
