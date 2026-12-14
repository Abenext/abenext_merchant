"""Prepare private Python candidates from an administrator-reviewed capture.

No generated module is imported or registered by this tool.
"""
import ast
import hashlib
import json
import os
import re
import tempfile
import textwrap
from pathlib import Path

from .capture import _write

EVENTS = {"Before Save": "before_save", "After Save": "on_update",
          "After Insert": "after_insert"}


def _render(source, permission=False):
    if not isinstance(source, str) or not source.strip():
        raise ValueError("Empty script")
    source = source.replace("\r\n", "\n").rstrip()
    tree = ast.parse(source)
    if permission:
        # Permission hooks may be called with a user other than the session user.
        expected = ast.parse("actor = frappe.session.user").body[0]
        matches = [n for n in tree.body if ast.dump(n) == ast.dump(expected)]
        if len(matches) != 1 or not any(
            isinstance(n, ast.Name) and n.id == "conditions" and isinstance(n.ctx, ast.Store)
            for n in ast.walk(tree)
        ):
            raise ValueError("Permission script requires manual adaptation")
        if source.count("actor = frappe.session.user") != 1:
            raise ValueError("Ambiguous actor assignment")
        source = source.replace("actor = frappe.session.user",
                                "actor = user or frappe.session.user", 1)
    source = source.replace("frappe.utils.sha256_hash(", "_sha256(")
    header = (
        '"""Private candidate; staging review required before activation."""\n'
        "import hashlib\nimport json\nimport frappe\n\n"
        "def _sha256(value):\n"
        "    return hashlib.sha256(str(value).encode('utf-8')).hexdigest()\n\n"
    )
    signature = "def run(user=None):\n" if permission else "def run(doc, method=None):\n"
    result = header + signature + textwrap.indent(source, "    ") + "\n"
    if permission:
        result += "    return conditions\n"
    compile(result, "<private candidate>", "exec")
    return result


def _prepare(root, private_dir, mapping):
    if not isinstance(mapping, dict) or not mapping or len(mapping) > 50:
        raise ValueError("Provide explicit script-name to module-name mapping")
    if any(not isinstance(v, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", v)
           or v in {"manifest", "__init__"} for v in mapping.values()):
        raise ValueError("Invalid Python module name")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("Duplicate module name")
    manifest = json.loads((root / "manifest.json").read_text())
    if manifest.get("format_version") != 1:
        raise ValueError("Unsupported capture manifest")
    rows = manifest["records"]
    candidates = []
    for name, module in mapping.items():
        matches = [r for r in rows if r.get("doctype") == "Server Script"
                   and r.get("name") == name and r.get("status") == "captured"]
        if len(matches) != 1:
            raise ValueError("Missing or ambiguous captured script: " + name)
        row = matches[0]
        if not re.fullmatch(r"[0-9]{4}\.json", row["file"]):
            raise ValueError("Invalid capture filename")
        path = root / row["file"]
        if path.is_symlink():
            raise ValueError("Symlink capture rejected")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError("Capture hash mismatch: " + name)
        doc = json.loads(raw)
        if doc.get("doctype") != "Server Script" or doc.get("name") != name:
            raise ValueError("Capture identity mismatch")
        kind = doc.get("script_type")
        permission = kind == "Permission Query"
        if not permission and (kind != "DocType Event" or doc.get("doctype_event") not in EVENTS):
            raise ValueError("Unsupported script event")
        if not doc.get("reference_doctype"):
            raise ValueError("Missing reference doctype")
        event = "permission_query_conditions" if permission else EVENTS[doc["doctype_event"]]
        content = _render(doc.get("script"), permission)
        candidates.append((module, content, {
            "name": name, "reference_doctype": doc["reference_doctype"],
            "candidate_event": event, "original_disabled": int(doc.get("disabled") or 0),
            "source_sha256": row["sha256"], "activated": False,
        }))
    # All selected candidates must compile before any output is created.
    output = Path(tempfile.mkdtemp(prefix="merchant-controllers-", dir=private_dir))
    summary = []
    for module, content, info in candidates:
        data = content.encode("utf-8")
        file = module + ".py"
        fd = os.open(output / file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        info.update(file=file, candidate_sha256=hashlib.sha256(data).hexdigest(),
                    syntax="passed")
        summary.append(info)
    _write(output / "manifest.json", {"format_version": 1, "records": summary})
    return {"candidate_directory": str(output), "prepared": len(summary),
            "activated": 0, "records": summary}


def prepare_controllers(review_name, mapping):
    """Bench-only, private filesystem output; no DB writes or hook changes."""
    import frappe
    if not isinstance(review_name, str) or not re.fullmatch(r"merchant-review-[A-Za-z0-9_-]+", review_name):
        raise ValueError("Use the capture directory basename")
    private_dir = Path(frappe.get_site_path("private")).resolve()
    root = private_dir / review_name
    if root.is_symlink() or not root.is_dir() or (root / "manifest.json").is_symlink():
        raise ValueError("Invalid review directory")
    return _prepare(root, private_dir, mapping)
