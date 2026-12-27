import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from abenext_merchant.support.voice_transfer_recovery import source_ended

AC="AC"+"a"*32
CA="CA"+"b"*32
AGENT="client:agent_"+"c"*40

class TransferRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.client=Mock()
        self.leg=SimpleNamespace(sid=CA,account_sid=AC,from_=AGENT,to="+15555550100",status="completed")
        self.client.calls.return_value.fetch.return_value=self.leg

    def test_terminal_source(self):
        self.assertTrue(source_ended(self.client,AC,CA,AGENT))

    def test_active_source(self):
        self.leg.status="in-progress"
        self.assertFalse(source_ended(self.client,AC,CA,AGENT))

    def test_wrong_account(self):
        with self.assertRaises(ValueError):
            source_ended(self.client,"wrong",CA,AGENT)

    def test_wrong_endpoint(self):
        with self.assertRaises(ValueError):
            source_ended(self.client,AC,CA,"client:other")

    def test_provider_error_is_not_terminal(self):
        self.client.calls.return_value.fetch.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError):
            source_ended(self.client,AC,CA,AGENT)

if __name__=="__main__":
    unittest.main()
