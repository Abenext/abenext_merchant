import json
import os
from pathlib import Path
import tempfile
import unittest
from abenext_merchant.support.twilio_provider import config_dir,load_config,verify,valid_config

AC="AC"+"a"*32
PN="PN"+"b"*32
CFG={"account_sid":AC,"auth_token":"c"*32,"phone_number_sid":PN,"business_number":"+12125550123"}


class TwilioProviderTest(unittest.TestCase):
    def test_unconfigured_never_requests(self):
        self.assertFalse(verify({},lambda *_:self.fail("unexpected request"))["configured"])

    def test_number_ownership_and_capabilities(self):
        def fetch(path,c):
            if path==AC:
                return {"sid":AC,"status":"active"}
            self.assertEqual(path,AC+"/IncomingPhoneNumbers/"+PN)
            return {"sid":PN,"account_sid":AC,"phone_number":CFG["business_number"],
                    "capabilities":{"voice":True,"sms":True}}
        r=verify(CFG,fetch)
        self.assertTrue(r["number_verified"])
        self.assertTrue(r["voice_capable"])
        self.assertTrue(r["sms_capable"])
        self.assertFalse(r["whatsapp_verified"])
        self.assertFalse(r["live_enabled"])
        self.assertNotIn(CFG["auth_token"],json.dumps(r))

    def test_reject_wrong_number(self):
        def fetch(path,c):
            return {"sid":AC,"status":"active"} if path==AC else {
                "sid":PN,"account_sid":"AC"+"d"*32,"phone_number":CFG["business_number"],
                "capabilities":{"voice":True}}
        self.assertFalse(verify(CFG,fetch)["voice_capable"])

    def test_invalid_path_never_requests(self):
        self.assertFalse(valid_config(dict(CFG,phone_number_sid="../Accounts")))
        self.assertFalse(verify(dict(CFG,account_sid="bad"),lambda *_:self.fail("unexpected"))["configured"])

    def test_private_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            private=Path(tmp)
            self.assertEqual(load_config(private),{})
            folder=config_dir(private,True)
            path=folder/"config.json"
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,"w") as f:
                json.dump(CFG,f)
            self.assertEqual(load_config(private),CFG)
            path.chmod(0o644)
            with self.assertRaises(ValueError):
                load_config(private)
