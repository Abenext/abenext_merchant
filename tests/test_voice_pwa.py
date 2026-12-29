import json
import unittest
from pathlib import Path

APP=Path(__file__).resolve().parents[1]/"abenext_merchant"

class VoicePWATest(unittest.TestCase):
    def test_manifest_scope(self):
        data=json.loads((APP/"public/voice/manifest.webmanifest").read_text())
        self.assertEqual(data["scope"],"/aripay-call/")
        self.assertEqual(data["start_url"],data["scope"])
        self.assertEqual(data["display"],"standalone")

    def test_launcher_has_no_credentials_or_token_request(self):
        html=(APP/"www/aripay-call/index.html").read_text()
        self.assertIn("/app?aripay_voice=1",html)
        self.assertNotIn("get_access_token",html)
        self.assertNotIn("frappe.session",html)

    def test_worker_uses_only_launcher_assets(self):
        worker=(APP/"www/aripay-call/sw.js").read_text()
        self.assertIn('request.method!=="GET"',worker)
        self.assertIn('url.origin!==self.location.origin',worker)
        self.assertIn('url.pathname===PAGE',worker)
        self.assertNotIn("/api/",worker)
        self.assertNotIn("/app?",worker)

if __name__=="__main__":
    unittest.main()
