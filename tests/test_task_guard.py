import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from abenext_merchant.support.task_guard import allowed
from abenext_merchant.support.task_bridge import record_names
from abenext_merchant.support.routing import Merchant,event_key
from abenext_merchant.support.inbox import open_store,store_events


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.root=tempfile.TemporaryDirectory()
        self.key=event_key("WhatsApp","123","m1")
        self.issue,self.comm=record_names(self.key)
        db=open_store(self.root.name)
        store_events(db,[{"key":self.key,"type":"message","data":{
            "source_id":"m1","idempotency_key":self.key,"sender":"923001234567",
            "merchant":"M","phone_id":"123"}}])
        db.close()
        self.incoming={"communication_medium":"Chat","sent_or_received":"Received",
            "reference_doctype":"Issue","reference_name":self.issue,"phone_no":"923001234567","message_id":"m1"}
        self.f=SimpleNamespace(session=SimpleNamespace(user="Administrator"),
            conf={"merchant_whatsapp_task_bridge_enabled":1,"merchant_whatsapp_phone_number_id":"123"},
            flags={"in_safe_exec":1,"merchant_whatsapp_verified_event":{
                "event_key":self.key,"issue":self.issue,"communication":self.comm,"merchant":"M","request_type":"Issue"}},
            get_site_path=lambda *_:self.root.name,
            db=SimpleNamespace(exists=lambda dt,*args:dt=="Issue",get_value=lambda *a,**k:self.incoming))
        self.assignee=patch("abenext_merchant.support.task_guard._assignee",return_value="agent")
        self.matches=patch("abenext_merchant.support.task_guard._matches",return_value=[Merchant("M","1","923001234567")])
        self.assignee.start()
        self.matches.start()
        self.addCleanup(self.assignee.stop)
        self.addCleanup(self.matches.stop)
        self.addCleanup(self.root.cleanup)

    def check(self):
        return allowed(self.f,self.issue,self.comm,"M","Issue","agent")

    def test_verified(self):
        self.assertTrue(self.check())

    def test_disabled_and_untrusted(self):
        self.f.conf["merchant_whatsapp_task_bridge_enabled"]=0
        self.assertFalse(self.check())
        self.f.conf["merchant_whatsapp_task_bridge_enabled"]=1
        self.f.flags.pop("merchant_whatsapp_verified_event")
        self.assertFalse(self.check())

    def test_direct_rpc_and_other_user(self):
        self.f.flags["in_safe_exec"]=0
        self.assertFalse(self.check())
        self.f.flags["in_safe_exec"]=1
        self.f.session.user="agent"
        self.assertFalse(self.check())

    def test_wrong_communication(self):
        self.incoming["message_id"]="wrong"
        self.assertFalse(self.check())

    def test_wrong_merchant(self):
        self.f.flags["merchant_whatsapp_verified_event"]["merchant"]="other"
        self.assertFalse(self.check())
