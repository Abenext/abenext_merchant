import unittest
from abenext_merchant.support.voice_team_status import classify

class TeamStatusTest(unittest.TestCase):
    def test_available(self):
        self.assertEqual(classify(True,{"devices":{"a":100},"owner":None},0,0),("ready",0))
    def test_offline(self):
        self.assertEqual(classify(True,{"devices":{},"owner":None},0,0),("offline",0))
    def test_reserved_without_browser(self):
        self.assertEqual(classify(True,{"devices":{},"owner":{"device":"a"}},0,0),("on_call",1))
    def test_durable_active_not_double_counted(self):
        self.assertEqual(classify(True,{"devices":{"a":100},"owner":{"device":"a"}},1,0),("on_call",1))
    def test_invitation(self):
        self.assertEqual(classify(True,{"devices":{"a":100},"owner":None},0,1),("ringing",0))
    def test_disabled(self):
        self.assertEqual(classify(False,{"devices":{"a":100},"owner":None},0,0),("disabled",0))
