"""No live Twilio calls: provider state and ownership regression tests."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import MagicMock
from .voice_external_conference import external_state
from .voice_webhooks import conference_route_allowed

class ExternalConferenceTests(TestCase):
    def setUp(self):
        self.client=MagicMock()
        self.provider={"account_sid":"AC"+"a"*32}
        self.state=NS(agent="agent@example.com",agent_call_sid="CA"+"1"*32,
            customer_call_sid="CA"+"2"*32,conference_sid="CF"+"3"*32,
            business_number="+12025550100")
        self.target="CA"+"4"*32
        self.journal={"status":"external_invited","source_user":self.state.agent,
            "source_call_sid":self.state.agent_call_sid,"customer_call_sid":self.state.customer_call_sid,
            "conference_sid":self.state.conference_sid,"target_call_sid":self.target,
            "destination":"+12025550101"}
        self.leg=NS(sid=self.target,account_sid=self.provider["account_sid"],
            to=self.journal["destination"],_from=self.state.business_number,status="ringing")
        self.client.calls.return_value.fetch.return_value=self.leg
        self.members=self.client.conferences.return_value.participants.list
        self.members.return_value=[]

    def result(self):
        return external_state(self.client,self.provider,self.state,self.journal)

    def test_ringing(self):
        self.assertEqual(self.result(),"ringing")

    def test_join_requires_verified_member(self):
        self.leg.status="in-progress"
        self.assertEqual(self.result(),"connecting")
        self.members.return_value=[NS(call_sid=self.target,conference_sid=self.state.conference_sid,status="connected")]
        self.assertEqual(self.result(),"connected")

    def test_terminal_states(self):
        for value in ("busy","failed","no-answer","completed","canceled"):
            with self.subTest(value=value):
                self.leg.status=value
                self.assertEqual(self.result(),"ended")

    def test_terminal_leg_still_in_conference(self):
        self.leg.status="completed"
        self.members.return_value=[NS(call_sid=self.target)]
        self.assertEqual(self.result(),"connecting")

    def test_original_legs_cannot_be_target(self):
        for target in (self.state.agent_call_sid,self.state.customer_call_sid):
            self.journal["target_call_sid"]=target
            with self.assertRaises(ValueError):
                self.result()
        self.client.calls.assert_not_called()

    def test_wrong_owner(self):
        self.journal["source_user"]="other@example.com"
        with self.assertRaises(ValueError):
            self.result()

    def test_wrong_provider_account(self):
        self.leg.account_sid="AC"+"b"*32
        with self.assertRaises(ValueError):
            self.result()

    def test_wrong_destination(self):
        self.leg.to="+12025550102"
        with self.assertRaises(ValueError):
            self.result()

    def test_uncertain_never_guesses_leg(self):
        self.journal["status"]="external_uncertain"
        self.assertEqual(self.result(),"uncertain")
        self.client.calls.assert_not_called()

    def test_internal_transfer_distinct(self):
        self.journal["status"]="invited"
        self.assertEqual(self.result(),"transfer_pending")
        self.client.calls.assert_not_called()

    def test_pilot_routing(self):
        number="+12025550101"
        self.assertTrue(conference_route_allowed({},number))
        self.assertTrue(conference_route_allowed({"conference_pilot_numbers":[number]},number))
        for allowed in ([],None,number,["+12025550102"]):
            self.assertFalse(conference_route_allowed({"conference_pilot_numbers":allowed},number))
