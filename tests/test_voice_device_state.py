import unittest
from abenext_merchant.support.voice_device_state import prune, touch, reserve, release, bind_outgoing


class VoiceDeviceStateTest(unittest.TestCase):
    def setUp(self):
        self.state = touch({}, "desktop", True, None, 0, 45, 90)
        self.state = touch(self.state, "phone", True, None, 0, 45, 90)

    def test_second_device_cannot_clear_or_claim_busy_agent(self):
        state, granted = reserve(self.state, "desktop", "first", "outgoing", 1, 90)
        self.assertTrue(granted)
        state = touch(state, "phone", True, None, 10, 45, 90)
        state = touch(state, "phone", False, None, 11, 45, 90)
        state = touch(state, "phone", True, None, 12, 45, 90)
        state, granted = reserve(state, "phone", "second", "incoming", 13, 90)
        self.assertFalse(granted)
        self.assertEqual(state["owner"]["device"], "desktop")

    def test_release_is_device_and_attempt_scoped(self):
        state, _ = reserve(self.state, "desktop", "first", "incoming", 1, 90)
        self.assertIsNotNone(release(state, "phone", "first", 2)["owner"])
        self.assertIsNotNone(release(state, "desktop", "old", 2)["owner"])
        state = release(state, "desktop", "first", 3)
        state, granted = reserve(state, "phone", "next", "outgoing", 4, 90)
        self.assertTrue(granted)
        self.assertEqual(release(state, "desktop", "first", 5)["owner"]["token"], "next")

    def test_expiry_and_owner_refresh(self):
        state, _ = reserve(self.state, "desktop", "first", "outgoing", 1, 90)
        state = touch(state, "desktop", True, "first", 30, 45, 90)
        state = touch(state, "phone", True, None, 60, 45, 90)
        self.assertEqual(prune(state, 80)["devices"], {"phone": 105})
        self.assertIsNotNone(prune(state, 119)["owner"])
        self.assertIsNone(prune(state, 120)["owner"])
        state = touch(state, "phone", True, None, 120, 45, 90)
        self.assertTrue(reserve(state, "phone", "next", "incoming", 121, 90)[1])

    def test_signed_outgoing_root_is_bound_once(self):
        state, _ = reserve(self.state, "desktop", "first", "outgoing", 1, 90)
        state, granted = bind_outgoing(state, "desktop", "first", "CA1", 2)
        self.assertTrue(granted)
        self.assertTrue(bind_outgoing(state, "desktop", "first", "CA1", 3)[1])
        self.assertFalse(bind_outgoing(state, "desktop", "first", "CA2", 3)[1])
        self.assertFalse(bind_outgoing(state, "phone", "first", "CA1", 3)[1])

    def test_unregistered_device_cannot_claim(self):
        self.assertFalse(reserve(self.state, "unknown", "first", "outgoing", 1, 90)[1])

    def test_incoming_claim_cannot_authorize_outgoing(self):
        state, _ = reserve(self.state, "desktop", "first", "incoming", 1, 90)
        self.assertFalse(bind_outgoing(state, "desktop", "first", "CA1", 2)[1])


if __name__ == "__main__":
    unittest.main()
