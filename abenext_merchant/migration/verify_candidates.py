"""Offline behavioral smoke tests for trusted, reviewed private controllers.

Run as a standalone Python process, not bench execute. No Frappe connection
is initialized. Mocking Frappe is not a sandbox for arbitrary Python code.
"""
import argparse
import hashlib
import json
import sys
import types
from pathlib import Path
from unittest.mock import Mock, patch


class Rejected(Exception):
    pass


class Doc(types.SimpleNamespace):
    def __getattr__(self, key):
        if key.startswith("__"):
            raise AttributeError(key)
        return None

    def get_doc_before_save(self):
        return self.old


def _fake(user="Administrator"):
    frappe = types.ModuleType("frappe")
    frappe.session = types.SimpleNamespace(user=user)
    frappe.PermissionError = Rejected
    frappe.db = Mock()
    frappe.db.exists.return_value = False
    frappe.db.get_value.return_value = None
    frappe.db.get_single_value.return_value = None
    frappe.db.escape.side_effect = lambda value: "'" + value.replace("'", "''") + "'"
    frappe.utils = types.SimpleNamespace(now_datetime=lambda: "2000-01-01 00:00:00")
    frappe.get_doc = Mock()
    frappe.get_all = Mock()
    frappe.delete_doc = Mock()

    def throw(message, *args, **kwargs):
        raise Rejected(message)

    frappe.throw = throw
    return frappe


def _load(directory):
    root = Path(directory).resolve()
    manifest = json.loads((root / "manifest.json").read_text())
    expected = {"task_completion.py", "task_assignment.py",
                "task_permissions.py", "email_intake.py"}
    rows = manifest["records"]
    if manifest.get("format_version") != 1 or len(rows) != 4 or {r["file"] for r in rows} != expected:
        raise ValueError("Unexpected controller manifest")
    sources = {}
    for row in rows:
        path = root / row["file"]
        if path.is_symlink() or row.get("activated") is not False:
            raise ValueError("Unexpected controller file or activation state")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["candidate_sha256"]:
            raise ValueError("Candidate hash mismatch: " + path.name)
        sources[path.stem] = compile(raw, path.name, "exec")
    return sources


def _run(sources, module, fake, *args, **kwargs):
    namespace = {"__name__": "_private_smoke_candidate"}
    with patch.dict(sys.modules, {"frappe": fake}):
        exec(sources[module], namespace)
        return namespace["run"](*args, **kwargs)


def _require(condition, message):
    if not condition:
        raise AssertionError(message)


def _no_writes(fake):
    for action in (fake.db.set_value, fake.delete_doc, fake.get_doc):
        _require(not action.called, "Unexpected persistence operation")


def verify(directory):
    sources = _load(directory)
    checks = {}

    def check(name, fn):
        try:
            fn()
        except Exception as exc:
            # Do not print potentially confidential exception messages or source.
            checks[name] = "FAIL: " + type(exc).__name__
        else:
            checks[name] = "PASS"

    def checklist():
        f = _fake()
        doc = Doc(status="Open", progress=0, checklist_json=json.dumps([
            {"text": "One", "done": True}, {"text": "Two", "done": False}]))
        _run(sources, "task_completion", f, doc)
        _require(doc.status == "In Progress" and doc.progress == 50, "Checklist progress")
        _no_writes(f)

    def completion():
        f = _fake()
        doc = Doc(status="Completed", progress=25)
        _run(sources, "task_completion", f, doc)
        _require(doc.progress == 100 and bool(doc.completed_at), "Completion timestamp")
        _no_writes(f)

    def reject_other_assignee():
        f = _fake("staff@example.invalid")
        doc = Doc(assigned_to="other@example.invalid", status="Open")
        try:
            _run(sources, "task_completion", f, doc)
        except Rejected:
            _no_writes(f)
            return
        raise AssertionError("Unauthorized assignment accepted")

    def permission_manager():
        f = _fake()
        _require(_run(sources, "task_permissions", f, user="Administrator") == "",
                 "Manager query restriction")

    def permission_staff():
        f = _fake()
        user = "staff@example.invalid"
        result = _run(sources, "task_permissions", f, user=user)
        _require(isinstance(result, str) and "assigned_to" in result
                 and "DocShare" in result and user in result, "Staff query restriction")
        _require(f.db.escape.called, "SQL escape not called")

    def shares_noop():
        f = _fake()
        doc = Doc(name="synthetic", doctype="Merchant Follow Up Task",
                  additional_assignees="", managed_task_shares="[]")
        _run(sources, "task_assignment", f, doc)
        _no_writes(f)

    def email_non_inbound():
        f = _fake()
        doc = Doc(sent_or_received="Sent", communication_medium="Email",
                  flags=Doc(in_receive=False))
        _run(sources, "email_intake", f, doc)
        _no_writes(f)

    def email_no_mailbox():
        f = _fake()
        doc = Doc(sent_or_received="Received", communication_medium="Email",
                  flags=Doc(in_receive=True))
        _run(sources, "email_intake", f, doc)
        _no_writes(f)

    for name, fn in [
        ("checklist_progress", checklist), ("completion_timestamp", completion),
        ("unauthorized_assignment_rejected", reject_other_assignee),
        ("manager_query", permission_manager), ("staff_query", permission_staff),
        ("empty_share_noop", shares_noop), ("outbound_email_ignored", email_non_inbound),
        ("unconfigured_mailbox_ignored", email_no_mailbox),
    ]:
        check(name, fn)
    return {"checks": checks, "passed": sum(v == "PASS" for v in checks.values()),
            "total": len(checks), "database_connected": False, "activated": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True)
    args = parser.parse_args()
    result = verify(args.directory)
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
