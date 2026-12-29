import unittest
from types import SimpleNamespace
from abenext_merchant.support.voice_outgoing_policy import customer_matches,agent_matches,conference_matches,consent_decision

AC="AC"+"a"*32
ROOT="CA"+"b"*32
LEG="CA"+"c"*32
NUMBER="+15555550100"
DEST="+15555550101"
AGENT="client:agent_"+"d"*40

class OutgoingPolicyTest(unittest.TestCase):
    def test_customer_identity(self):
        c=SimpleNamespace(sid=LEG,account_sid=AC,from_=NUMBER,to=DEST,direction="outbound-api")
        self.assertTrue(customer_matches(c,AC,LEG,NUMBER,DEST))
        self.assertFalse(customer_matches(c,AC,ROOT,NUMBER,DEST))
        self.assertFalse(customer_matches(c,AC,LEG,DEST,NUMBER))
        self.assertFalse(customer_matches(c,"wrong",LEG,NUMBER,DEST))
        c.direction="inbound"
        self.assertFalse(customer_matches(c,AC,LEG,NUMBER,DEST))

    def test_agent_identity(self):
        c=SimpleNamespace(sid=ROOT,account_sid=AC,from_=AGENT)
        self.assertTrue(agent_matches(c,AC,ROOT,AGENT))
        self.assertFalse(agent_matches(c,AC,ROOT,"client:other"))
        self.assertFalse(agent_matches(c,AC,LEG,AGENT))

    def test_conference_identity(self):
        c=SimpleNamespace(account_sid=AC,friendly_name="aripay-"+ROOT)
        self.assertTrue(conference_matches(c,AC,ROOT))
        self.assertFalse(conference_matches(c,AC,LEG))
        self.assertFalse(conference_matches(c,"wrong",ROOT))

    def test_only_explicit_dtmf_consent(self):
        self.assertTrue(consent_decision("1"))
        for value in (None,"","2","0","11",1,True):
            self.assertFalse(consent_decision(value))

if __name__=="__main__":
    unittest.main()
