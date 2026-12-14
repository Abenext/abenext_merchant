import unittest
from abenext_merchant.support.ringcentral import configuration,normalize_number,targets


class RingCentralTest(unittest.TestCase):
    def test_disabled_by_default(self):
        self.assertEqual(configuration({}),{"enabled":False,"configured":False,"client_id":None})
        cfg={"merchant_ringcentral_client_id":"Example_client_id"}
        self.assertIsNone(configuration(cfg)["client_id"])
        cfg["merchant_ringcentral_enabled"]=1
        self.assertEqual(configuration(cfg)["client_id"],"Example_client_id")

    def test_invalid_client_id(self):
        cfg={"merchant_ringcentral_enabled":1,"merchant_ringcentral_client_id":"bad&clientSecret=abc"}
        self.assertFalse(configuration(cfg)["configured"])
        self.assertIsNone(configuration(cfg)["client_id"])

    def test_numbers(self):
        self.assertEqual(normalize_number("+1 (212) 555-0123"),"+12125550123")
        self.assertIsNone(normalize_number("2125550123"))
        self.assertIsNone(normalize_number("+12125550123;ext=2"))
        self.assertIsNone(normalize_number("+012125550123"))
        self.assertEqual(targets({"cell_number":"+12125550123","business_phone_number":"+1 212 555 0123"}),
                         [{"label":"Cell Number","number":"+12125550123"}])
