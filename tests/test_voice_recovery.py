import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from abenext_merchant.support.voice_recovery import leg_state, conference_ended

ACCOUNT="AC"+"a"*32
ROOT="CA"+"b"*32
CF="CF"+"c"*32
AGENT="client:agent_"+"d"*40


class VoiceRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.client=Mock()
        self.leg=SimpleNamespace(sid=ROOT,account_sid=ACCOUNT,from_=AGENT,to="+15555550100",status="in-progress")
        self.client.calls.return_value.fetch.return_value=self.leg
        self.cf=SimpleNamespace(sid=CF,account_sid=ACCOUNT,friendly_name="aripay-"+ROOT,status="completed")
        self.client.conferences.return_value.fetch.return_value=self.cf

    def test_active_leg_is_not_ended(self):
        for status in ("queued","ringing","in-progress"):
            self.leg.status=status
            self.assertEqual(leg_state(self.client,ACCOUNT,AGENT,ROOT),"active")

    def test_terminal_leg(self):
        for status in ("completed","busy","failed","no-answer","canceled"):
            self.leg.status=status
            self.assertEqual(leg_state(self.client,ACCOUNT,AGENT,ROOT),"ended")

    def test_wrong_owner_account_or_sid(self):
        self.leg.status="completed"
        self.assertEqual(leg_state(self.client,ACCOUNT,"client:other",ROOT),"unknown")
        self.assertEqual(leg_state(self.client,"AC"+"f"*32,AGENT,ROOT),"unknown")
        self.assertEqual(leg_state(self.client,ACCOUNT,AGENT,"CA"+"e"*32),"unknown")

    def test_provider_failure_is_unknown(self):
        self.client.calls.return_value.fetch.side_effect=TimeoutError()
        self.assertEqual(leg_state(self.client,ACCOUNT,AGENT,ROOT),"unknown")

    def test_invalid_sid_not_fetched(self):
        self.assertEqual(leg_state(self.client,ACCOUNT,AGENT,"bad"),"unknown")
        self.client.calls.assert_not_called()

    def test_verified_conference_terminal(self):
        self.assertTrue(conference_ended(self.client,ACCOUNT,ROOT,CF))
        self.cf.status="in-progress"
        self.assertFalse(conference_ended(self.client,ACCOUNT,ROOT,CF))

    def test_conference_mismatch(self):
        self.cf.friendly_name="other"
        self.assertFalse(conference_ended(self.client,ACCOUNT,ROOT,CF))
        self.cf.friendly_name="aripay-"+ROOT
        self.cf.account_sid="AC"+"f"*32
        self.assertFalse(conference_ended(self.client,ACCOUNT,ROOT,CF))

    def test_conference_failure_does_not_clear(self):
        self.client.conferences.return_value.fetch.side_effect=TimeoutError()
        self.assertFalse(conference_ended(self.client,ACCOUNT,ROOT,CF))


if __name__=="__main__":
    unittest.main()
