import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from abenext_merchant.support.voice_transfer_policy import target_state, recording_blocks_transfer

AC="AC"+"a"*32
CA="CA"+"b"*32
CF="CF"+"c"*32
ENDPOINT="client:agent_"+"d"*40

class TransferPolicyTest(unittest.TestCase):
    def setUp(self):
        self.client=Mock()
        self.leg=SimpleNamespace(sid=CA,account_sid=AC,to=ENDPOINT,status="in-progress")
        self.member=SimpleNamespace(call_sid=CA,conference_sid=CF,status="connected")
        self.client.calls.return_value.fetch.return_value=self.leg
        self.client.conferences.return_value.participants.return_value.fetch.return_value=self.member

    def test_joined(self):
        self.assertEqual(target_state(self.client,AC,CF,CA,ENDPOINT),"joined")

    def test_ringing(self):
        self.leg.status="ringing"
        self.assertEqual(target_state(self.client,AC,CF,CA,ENDPOINT),"pending")

    def test_terminal(self):
        self.leg.status="no-answer"
        self.assertEqual(target_state(self.client,AC,CF,CA,ENDPOINT),"ended")

    def test_wrong_account(self):
        self.leg.account_sid="other"
        with self.assertRaises(ValueError):
            target_state(self.client,AC,CF,CA,ENDPOINT)

    def test_wrong_identity(self):
        with self.assertRaises(ValueError):
            target_state(self.client,AC,CF,CA,"client:other")

    def test_wrong_conference(self):
        self.member.conference_sid="other"
        with self.assertRaises(ValueError):
            target_state(self.client,AC,CF,CA,ENDPOINT)

    def test_recording_guard(self):
        for status in ("in-progress","paused","processing","unknown"):
            self.assertTrue(recording_blocks_transfer([SimpleNamespace(account_sid=AC,status=status)],AC))
        self.assertFalse(recording_blocks_transfer([SimpleNamespace(account_sid=AC,status="completed")],AC))
        self.assertTrue(recording_blocks_transfer([SimpleNamespace(account_sid="other",status="completed")],AC))

if __name__=="__main__":
    unittest.main()
