import tempfile
import unittest

from abenext_merchant.support.inbox import open_store, store_events
from abenext_merchant.support.chat_store import bind_messages, history, window_open, claim_send, finish_send


class ChatStoreTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=open_store(self.temp.name)
        self.number="923001234567"
        self.event={"key":"one","type":"message","data":{
            "sender":self.number,"phone_id":"123","timestamp":100000,"body":"hello","kind":"text"}}
        bind_messages([self.event],[{"name":"M1","cell_number":"+92 300 1234567"}])
        store_events(self.db,[self.event])

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_history_isolation(self):
        self.assertEqual(history(self.db,"M1","123",self.number)[0]["body"],"hello")
        self.assertEqual(history(self.db,"M2","123",self.number),[])
        self.assertEqual(history(self.db,"M1","456",self.number),[])
        self.assertEqual(history(self.db,"M1","123","923000000000"),[])

    def test_binding_not_changed_on_replay(self):
        bind_messages([self.event],[{"name":"M2","cell_number":"+923001234567"}])
        self.assertEqual(store_events(self.db,[self.event])["duplicates"],1)
        self.assertEqual(history(self.db,"M2","123",self.number),[])

    def test_window(self):
        self.assertTrue(window_open(self.db,"M1","123",self.number,100001))
        self.assertFalse(window_open(self.db,"M1","123",self.number,100000+86400))
        self.assertFalse(window_open(self.db,"M1","123",self.number,99999))

    def test_outbound_once_and_receipt(self):
        args=("a"*32,"M1","123",self.number,"agent","reply",100001)
        self.assertEqual(claim_send(self.db,*args),(True,"sending"))
        self.assertEqual(claim_send(self.db,*args),(False,"sending"))
        with self.assertRaises(ValueError):
            claim_send(self.db,*args[:5],"different",100001)
        finish_send(self.db,args[0],"accepted","out-1")
        store_events(self.db,[{"key":"status","type":"status","data":{
            "source_id":"out-1","phone_id":"123","recipient":self.number,
            "status":"read","timestamp":100002}}])
        self.assertEqual(history(self.db,"M1","123",self.number)[-1]["status"],"read")

    def test_ambiguous_binding(self):
        bind_messages([self.event],[{"name":"M1","cell_number":"+"+self.number},
                                    {"name":"M2","business_phone_number":"+"+self.number}])
        self.assertIsNone(self.event["data"]["merchant"])
