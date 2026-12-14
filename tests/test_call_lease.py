import tempfile
import unittest
from abenext_merchant.support.inbox import open_store
from abenext_merchant.support.call_signals import claim,result,renew_lease,expired_calls

SDP="v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=rtpmap:111 opus/48000/2\r\na=fingerprint:sha-256 AB:CD\r\na=ice-ufrag:a\r\na=ice-pwd:b\r\n"

class LeaseTest(unittest.TestCase):
    def test_expired_cannot_revive(self):
        with tempfile.TemporaryDirectory() as directory:
            db=open_store(directory)
            key="a"*32
            claim(db,key,"M","123","923001234567","agent",SDP,100)
            result(db,key,"requested","wacid.test")
            self.assertTrue(renew_lease(db,key,"agent",101))
            self.assertFalse(renew_lease(db,key,"other",102))
            self.assertEqual(expired_calls(db,145),[])
            self.assertEqual(expired_calls(db,146),[(key,"123","wacid.test")])
            self.assertFalse(renew_lease(db,key,"agent",146))
            db.close()

    def test_orphan_known_call(self):
        with tempfile.TemporaryDirectory() as directory:
            db=open_store(directory)
            key="b"*32
            claim(db,key,"M","123","923001234567","agent",SDP,100)
            result(db,key,"requested","wacid.test")
            self.assertEqual(expired_calls(db,160),[(key,"123","wacid.test")])
            db.close()
