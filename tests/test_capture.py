import hashlib
import json
import stat
import tempfile
import unittest
from pathlib import Path

from abenext_merchant.migration.capture import _capture, _validate


class CaptureTest(unittest.TestCase):
    def test_explicit_selection_deduplicates(self):
        self.assertEqual(_validate({"Report": ["A", "A"]}), [("Report", "A")])

    def test_rejects_business_data_and_invalid_inputs(self):
        for records in ({"Customer": ["A"]}, {"Merchant Follow Up Task": ["A"]},
                        {"Report": "A"}, {"Report": [""]}, {}, None):
            with self.subTest(records=records):
                with self.assertRaises(ValueError):
                    _validate(records)

    def test_manifest_hash_permissions_and_missing(self):
        pairs = _validate({"Report": ["A", "../B"]})
        with tempfile.TemporaryDirectory() as temp:
            result = _capture(pairs, temp, lambda kind, name: {"name": name} if name == "A" else None)
            root = Path(result["review_directory"])
            self.assertEqual(result["captured"], 1)
            self.assertEqual(len(result["missing"]), 1)
            self.assertEqual(stat.S_IMODE(root.stat().st_mode), 0o700)
            source = root / "0001.json"
            self.assertEqual(stat.S_IMODE(source.stat().st_mode), 0o600)
            manifest = json.loads((root / "manifest.json").read_text())
            self.assertEqual(manifest["records"][0]["sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertFalse((root / "0002.json").exists())

    def test_failure_does_not_leak_exception_text(self):
        def load(kind, name):
            raise RuntimeError("private value")
        with tempfile.TemporaryDirectory() as temp:
            result = _capture([("Report", "A")], temp, load)
            self.assertEqual(result["failed"][0]["error_type"], "RuntimeError")
            self.assertNotIn("private value", str(result))
