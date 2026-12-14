import hashlib
import json
import stat
import tempfile
import unittest
from pathlib import Path

from abenext_merchant.migration.prepare_assets import _prepare, _root


class PrepareAssetsTest(unittest.TestCase):
    def _capture(self, directory, docs):
        root = Path(directory) / "merchant-review-test"
        root.mkdir()
        rows = []
        for index, doc in enumerate(docs, 1):
            filename = f"{index:04d}.json"
            raw = json.dumps(doc).encode("utf-8")
            (root / filename).write_bytes(raw)
            rows.append({"doctype": doc["doctype"], "name": doc["name"],
                         "file": filename, "status": "captured",
                         "sha256": hashlib.sha256(raw).hexdigest()})
        (root / "manifest.json").write_text(json.dumps({"format_version": 1, "records": rows}))
        return root

    def test_extract_exact_assets_and_preserve_metadata(self):
        docs = [
            {"doctype": "Custom HTML Block", "name": "Dashboard", "html": "<p>é</p>\n",
             "script": "return 1;\n", "style": ".a {} "},
            {"doctype": "Workspace", "name": "Desk", "content": "[]"},
            {"doctype": "Report", "name": "Report", "query": "SELECT 1", "javascript": "// report"},
            {"doctype": "Print Format", "name": "Print", "html": "{{ doc.name }}", "css": "p {}"},
            {"doctype": "Notification", "name": "Disabled", "enabled": 0, "message": "Hello",
             "condition": "doc.status == 'Open'"},
            {"doctype": "Server Script", "name": "Skip", "script": "pass"},
        ]
        with tempfile.TemporaryDirectory() as temp:
            root = self._capture(temp, docs)
            result = _prepare(root, temp)
            self.assertEqual(result["prepared"], 5)
            self.assertEqual(result["extracted_assets"], 10)
            self.assertEqual(result["activated"], 0)
            output = Path(result["candidate_directory"])
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o700)
            self.assertEqual((output / "0001/block.html").read_bytes(), docs[0]["html"].encode())
            self.assertEqual((output / "0001/record.json").read_bytes(), (root / "0001.json").read_bytes())
            self.assertEqual(stat.S_IMODE((output / "0001/block.js").stat().st_mode), 0o600)
            self.assertEqual(result["records"][4]["original_enabled"], 0)

    def test_tampering_stops_before_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = self._capture(temp, [{"doctype": "Report", "name": "R", "query": "SELECT 1"}])
            (root / "0001.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                _prepare(root, temp)
            self.assertEqual(list(Path(temp).glob("merchant-assets-*")), [])

    def test_invalid_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                _root(Path(temp), "../merchant-review-test")
