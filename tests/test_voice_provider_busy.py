import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from abenext_merchant.support.voice_provider_busy import provider_busy, check, provider_busy_reason, check_reason


ACCOUNT = "AC" + "a" * 32
AGENT = "client:agent_" + "b" * 40
ROOT = "CA" + "c" * 32
OTHER = "CA" + "d" * 32


def leg(call_sid=ROOT, account=ACCOUNT, from_=AGENT, to="+15555550100"):
    return SimpleNamespace(sid=call_sid, account_sid=account, from_=from_, to=to)


class ProviderBusyTest(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.calls.list.return_value = []

    def test_three_agents_with_shared_caller_id(self):
        agents=["client:agent_"+c*40 for c in "bdf"]
        legs=[leg("CA"+c*32,from_=a,to="+15555550100")
              for c,a in zip("abc",agents)]
        # All agents share one PSTN caller ID, but the provider lookup is
        # scoped to their independent SDK endpoint and current root.
        def listed(status,limit,**filters):
            return [x for x in legs if status=="in-progress" and
                    all(getattr(x,k)==v for k,v in filters.items())]
        self.client.calls.list.side_effect=listed
        for agent,current in zip(agents,legs):
            self.assertIsNone(provider_busy_reason(self.client,ACCOUNT,agent,
                                                   exclude_sid=current.sid,include_pending=True))
            self.assertTrue(provider_busy(self.client,ACCOUNT,agent))
        legs.pop(0)
        self.assertFalse(provider_busy(self.client,ACCOUNT,agents[0]))
        self.assertTrue(provider_busy(self.client,ACCOUNT,agents[1]))
        self.assertTrue(provider_busy(self.client,ACCOUNT,agents[2]))

    def test_idle_checks_both_directions(self):
        self.assertFalse(provider_busy(self.client, ACCOUNT, AGENT))
        self.assertEqual(self.client.calls.list.call_count, 2)

    def test_existing_outgoing_is_busy_without_browser_state(self):
        self.client.calls.list.return_value = [leg()]
        self.assertTrue(provider_busy(self.client, ACCOUNT, AGENT))

    def test_existing_incoming_is_busy(self):
        self.client.calls.list.side_effect = [[], [leg(from_="+15555550100", to=AGENT)]]
        self.assertTrue(provider_busy(self.client, ACCOUNT, AGENT))

    def test_current_outgoing_root_excluded(self):
        self.client.calls.list.side_effect = [[leg()], []]
        self.assertFalse(provider_busy(self.client, ACCOUNT, AGENT, exclude_sid=ROOT))

    def test_twilio_v9_current_root_excluded(self):
        current = SimpleNamespace(sid=ROOT, account_sid=ACCOUNT, _from=AGENT, to=None)
        self.client.calls.list.side_effect = [[current], [], [current], [], [], []]
        self.assertIsNone(provider_busy_reason(self.client, ACCOUNT, AGENT, exclude_sid=ROOT, include_pending=True))
        self.assertEqual(self.client.calls.list.call_count, 6)
        self.assertEqual(self.client.calls.list.call_args_list[0].kwargs["from_"], AGENT)

    def test_twilio_v9_competing_call_blocks(self):
        self.client.calls.list.return_value = [SimpleNamespace(sid=OTHER, account_sid=ACCOUNT, _from=AGENT, to=None)]
        self.assertEqual(provider_busy_reason(self.client, ACCOUNT, AGENT, exclude_sid=ROOT), "another_provider_call_active")

    def test_twilio_v9_missing_sender_fails_closed(self):
        self.client.calls.list.return_value = [SimpleNamespace(sid=ROOT, account_sid=ACCOUNT, _from=None, to=None)]
        self.assertEqual(provider_busy_reason(self.client, ACCOUNT, AGENT, exclude_sid=ROOT), "provider_call_identity_mismatch")

    def test_second_root_blocks(self):
        self.client.calls.list.return_value = [leg(), leg(OTHER)]
        self.assertTrue(provider_busy(self.client, ACCOUNT, AGENT, exclude_sid=ROOT))

    def test_ringing_blocks_new_outgoing_or_routing(self):
        self.client.calls.list.side_effect = [[], [], [], [leg(from_="+15555550100", to=AGENT)]]
        self.assertTrue(provider_busy(self.client, ACCOUNT, AGENT, include_pending=True))
        self.assertEqual(self.client.calls.list.call_args.kwargs["status"], "ringing")

    def test_queued_blocks_routing(self):
        self.client.calls.list.side_effect = [[], [], [], [], [leg()]]
        self.assertTrue(provider_busy(self.client, ACCOUNT, AGENT, include_pending=True))

    def test_failure_is_not_idle(self):
        self.client.calls.list.side_effect = TimeoutError()
        self.assertTrue(provider_busy(self.client, ACCOUNT, AGENT))
        self.assertTrue(check({}, AGENT, client=self.client))

    def test_wrong_account_or_endpoint_is_not_idle(self):
        self.client.calls.list.return_value = [leg(account="AC" + "e" * 32)]
        self.assertTrue(provider_busy(self.client, ACCOUNT, AGENT))
        self.client.calls.list.return_value = [leg(from_="client:someone_else")]
        self.assertTrue(provider_busy(self.client, ACCOUNT, AGENT))

    def test_reason_reports_competing_call(self):
        self.client.calls.list.return_value = [leg(OTHER)]
        self.assertEqual(provider_busy_reason(self.client, ACCOUNT, AGENT, exclude_sid=ROOT), "another_provider_call_active")

    def test_reason_reports_lookup_error_without_raw_exception(self):
        err = RuntimeError("private provider response")
        err.code = 20003
        self.client.calls.list.side_effect = err
        self.assertEqual(check_reason({"account_sid": ACCOUNT}, AGENT, client=self.client), "provider_lookup_error_20003")

    def test_reason_idle_is_none(self):
        self.assertIsNone(check_reason({"account_sid": ACCOUNT}, AGENT, client=self.client))

    def test_invalid_exclusion_is_not_idle(self):
        self.assertTrue(provider_busy(self.client, ACCOUNT, AGENT, exclude_sid="bad"))
        self.client.calls.list.assert_not_called()


if __name__ == "__main__":
    unittest.main()
