import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from abenext_merchant.migration.verify_candidates import _fake, _load, _run, Doc


class OfflineVerificationTest(unittest.TestCase):
    def test_run_uses_fake_frappe(self):
        source = compile("import frappe\ndef run(doc):\n    return frappe.session.user", "<test>", "exec")
        self.assertEqual(_run({"sample": source}, "sample", _fake("synthetic"), Doc()), "synthetic")

    def test_manifest_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rows = []
            for name in ("task_completion.py", "task_assignment.py", "task_permissions.py", "email_intake.py"):
                content = b"def run(): pass\n"
                (root / name).write_bytes(content)
                rows.append({"file": name, "activated": False,
                             "candidate_sha256": hashlib.sha256(content).hexdigest()})
            (root / "manifest.json").write_text(json.dumps({"format_version": 1, "records": rows}))
            self.assertEqual(len(_load(root)), 4)
            (root / "email_intake.py").write_text("pass")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                _load(root)
