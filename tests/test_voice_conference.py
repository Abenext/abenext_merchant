import unittest
from unittest.mock import Mock
from abenext_merchant.support.voice_conference import sid, audio_url, set_participant_hold, invite_agent

class VoiceConferenceTest(unittest.TestCase):
    def test_invalid_identifiers(self):
        for value in ("", "../x", "CA"+"a"*32):
            with self.assertRaises(ValueError):
                sid(value,"CF")

    def test_audio_requires_https(self):
        for value in ("http://example.com/music.mp3","https://user:pass@example.com/a","file:///tmp/a"):
            with self.assertRaises(ValueError):
                audio_url(value)

    def test_hold_and_resume(self):
        client=Mock()
        conference="CF"+"a"*32
        participant="CA"+"b"*32
        target=client.conferences.return_value.participants.return_value
        set_participant_hold(client,conference,participant,True,"https://example.com/music.mp3")
        target.update.assert_called_once_with(hold=True,hold_url="https://example.com/music.mp3",hold_method="GET")
        target.reset_mock()
        set_participant_hold(client,conference,participant,False)
        target.update.assert_called_once_with(hold=False)

    def test_reject_invalid_agent(self):
        client=Mock()
        with self.assertRaises(ValueError):
            invite_agent(client,"CF"+"a"*32,"+12125550123","unknown")
        client.conferences.assert_not_called()

if __name__ == "__main__":
    unittest.main()
