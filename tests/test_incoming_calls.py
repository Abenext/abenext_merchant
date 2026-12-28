import tempfile
import unittest
from abenext_merchant.support.inbox import open_store
from abenext_merchant.support.incoming_calls import ingest,ringing,get_offer,reserve,reserve_reject
from abenext_merchant.support.call_signals import view

SDP="v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=rtpmap:111 opus/48000/2\r\na=fingerprint:sha-256 AB:CD\r\na=ice-ufrag:a\r\na=ice-pwd:b\r\n"
PHONE="123"
NUMBER="923001234567"

class IncomingTest(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.db=open_store(self.folder.name)
        self.addCleanup(self.folder.cleanup)
        self.addCleanup(self.db.close)
        self.merchants=[{"name":"M","cell_number":"+"+NUMBER}]

    def push(self,event="connect",now=100,rows=None,provider="wacid.test"):
        item={"id":provider,"from":NUMBER,"timestamp":str(now),"direction":"USER_INITIATED",
              "event":event,"session":{"sdp_type":"offer","sdp":SDP}}
        ingest(self.db,{"entry":[{"changes":[{"field":"calls","value":{
            "metadata":{"phone_number_id":PHONE},"calls":[item]}}]}]},PHONE,NUMBER,
            self.merchants if rows is None else rows,now)

    def test_scoped_offer_and_reservation(self):
        self.push()
        key=ringing(self.db,"M",PHONE,NUMBER,101)["id"]
        self.assertIsNone(get_offer(self.db,key,"other",PHONE,NUMBER,101))
        self.assertEqual(get_offer(self.db,key,"M",PHONE,NUMBER,101),SDP)
        self.assertEqual(reserve(self.db,key,"M",PHONE,NUMBER,"agent","a"*32,SDP,101),"wacid.test")
        self.assertIsNone(ringing(self.db,"M",PHONE,NUMBER,101))
        self.assertIsNone(view(self.db,"a"*32,"other",101))
        with self.assertRaises(ValueError):
            reserve(self.db,key,"M",PHONE,NUMBER,"agent2","b"*32,SDP,101)
        self.push("terminate",102)
        self.assertEqual(view(self.db,"a"*32,"agent",103)["state"],"ended")

    def test_incoming_shares_outgoing_capacity(self):
        from abenext_merchant.support.call_signals import claim,result
        for i in range(3):
            claim(self.db,str(i)*32,"M",PHONE,NUMBER,str(i),SDP,100)
        self.push()
        key=ringing(self.db,"M",PHONE,NUMBER,101)["id"]
        with self.assertRaises(ValueError):
            reserve(self.db,key,"M",PHONE,NUMBER,"incoming","a"*32,SDP,101)
        result(self.db,"1"*32,"ended")
        self.assertEqual(reserve(self.db,key,"M",PHONE,NUMBER,"incoming","a"*32,SDP,102),"wacid.test")

    def test_terminate_before_connect_and_replay(self):
        self.push("terminate")
        self.push("connect",101)
        self.assertIsNone(ringing(self.db,"M",PHONE,NUMBER,102))

    def test_reject_once(self):
        self.push()
        key=ringing(self.db,"M",PHONE,NUMBER,101)["id"]
        self.assertEqual(reserve_reject(self.db,key,"M",PHONE,NUMBER,101),"wacid.test")
        self.assertIsNone(reserve_reject(self.db,key,"M",PHONE,NUMBER,101))

    def test_pending_call_requires_one_active_unexpired_record(self):
        from abenext_merchant.support.incoming_calls import pending_call
        self.push(now=100)
        self.assertIsNotNone(pending_call(self.db,PHONE,NUMBER,101))
        self.assertIsNone(pending_call(self.db,PHONE,NUMBER,126))
        self.push(now=101,provider="wacid.second")
        self.assertIsNone(pending_call(self.db,PHONE,NUMBER,102))
    def test_ambiguous_and_expired(self):
        self.push(rows=self.merchants+[{"name":"X","cell_number":"+"+NUMBER}])
        self.push(now=101)
        self.assertIsNone(ringing(self.db,"M",PHONE,NUMBER,101))
