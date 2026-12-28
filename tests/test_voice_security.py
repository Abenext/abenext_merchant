import unittest
from types import SimpleNamespace
from abenext_merchant.support.voice_security import valid_base,consent_evidence,owner_matches,agent_leg_matches

class VoiceSecurityTest(unittest.TestCase):
    def test_base_valid(self):
        self.assertTrue(valid_base("https://erp.example.com"))
        self.assertTrue(valid_base("https://erp.example.com/"))

    def test_base_rejects_invalid(self):
        for value in ("http://erp.example.com","https://","https://user@erp.example.com","https://erp.example.com/path","https://erp.example.com?","https://erp.example.com#","https://erp.example.com:80","https://erp.example.com:bad","https://erp.example.com\n","https://erp.example.com\\evil"):
            self.assertFalse(valid_base(value),value)

    def test_denial_sticky(self):
        self.assertEqual(consent_evidence({"leg":"A","granted":False},"A",True),{"leg":"A","granted":False})

    def test_wrong_leg_cannot_grant(self):
        self.assertFalse(consent_evidence({"leg":"A","granted":True},"B",True)["granted"])

    def test_explicit_consent(self):
        self.assertTrue(consent_evidence(None,"A",True)["granted"])
        self.assertFalse(consent_evidence(None,"A","true")["granted"])

    def test_owner_race(self):
        state=dict(agent="a",agent_call_sid="A",customer_call_sid="B",conference_sid="C",business_number="D",root_call_sid="R",status="active")
        self.assertTrue(owner_matches(state,state))
        for k in state:
            self.assertFalse(owner_matches(dict(state,**{k:"changed"}),state),k)

    def test_agent_leg(self):
        leg=SimpleNamespace(sid="A",account_sid="AC",from_="client:agent",to="customer",status="in-progress")
        self.assertTrue(agent_leg_matches(leg,"AC","A","client:agent"))
        self.assertFalse(agent_leg_matches(leg,"wrong","A","client:agent"))
        self.assertFalse(agent_leg_matches(leg,"AC","A","client:other"))
        leg.status="completed"
        self.assertFalse(agent_leg_matches(leg,"AC","A","client:agent"))

if __name__=="__main__":
    unittest.main()


class MultiUserTestDestinations(unittest.TestCase):
    def test_three_explicit_destinations(self):
        from abenext_merchant.support.voice_security import test_numbers
        self.assertEqual(test_numbers("+12025550101\n+12025550102\n+12025550103"),["+12025550101","+12025550102","+12025550103"])
        with self.assertRaises(ValueError):
            test_numbers("+12025550101\n+12025550102\n+12025550103\n+12025550104")
        with self.assertRaises(ValueError):
            test_numbers("*")
