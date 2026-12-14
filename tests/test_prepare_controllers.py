import hashlib
import json
import stat
import tempfile
import unittest
from pathlib import Path

from abenext_merchant.migration.prepare_controllers import _prepare, _render


class PrepareControllersTest(unittest.TestCase):
    def test_document_wrapper_compiles(self):
        candidate = _render("doc.progress = 100")
        self.assertIn("def run(doc, method=None):", candidate)
        self.assertIn("    doc.progress = 100", candidate)
        compile(candidate, "<test>", "exec")

    def test_permission_wrapper_uses_requested_user(self):
        candidate = _render('actor = frappe.session.user\nconditions = actor', True)
        self.assertIn("actor = user or frappe.session.user", candidate)
        self.assertIn("return conditions", candidate)
        with self.assertRaises(ValueError):
            _render("conditions = ''", True)

    def test_hash_helper(self):
        self.assertIn("_sha256(str(doc.name))",
                      _render("doc.key = frappe.utils.sha256_hash(str(doc.name))"))

    def test_capture_preparation_and_tamper_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "merchant-review-test"
            root.mkdir()
            raw = json.dumps({"doctype": "Server Script", "name": "Sample",
                              "reference_doctype": "Task", "script_type": "DocType Event",
                              "doctype_event": "After Insert", "disabled": 1,
                              "script": "doc.progress = 0"}).encode()
            source = root / "0001.json"
            source.write_bytes(raw)
            (root / "manifest.json").write_text(json.dumps({"format_version": 1, "records": [{
                "doctype": "Server Script", "name": "Sample", "status": "captured",
                "file": "0001.json", "sha256": hashlib.sha256(raw).hexdigest()}]}))
            result = _prepare(root, directory, {"Sample": "intake"})
            self.assertEqual(result["prepared"], 1)
            self.assertEqual(result["activated"], 0)
            self.assertEqual(result["records"][0]["original_disabled"], 1)
            output = Path(result["candidate_directory"])
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE((output / "intake.py").stat().st_mode), 0o600)
            source.write_bytes(raw + b" ")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                _prepare(root, directory, {"Sample": "intake"})

    def test_syntax_error_rejected(self):
        with self.assertRaises(SyntaxError):
            _render("if:")
