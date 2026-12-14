"""Read-only metadata capture for administrator review; never a live import."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

ALLOWED_TYPES = frozenset({
    "DocType", "Custom Field", "Property Setter", "Custom HTML Block",
    "Workspace", "Server Script", "Client Script", "Report", "Print Format",
    "Notification",
})


def _validate(records):
    if not isinstance(records, dict) or not records:
        raise ValueError("Provide a nonempty mapping of metadata types to exact record names")
    pairs = []
    for kind, names in records.items():
        if kind not in ALLOWED_TYPES:
            raise ValueError("Unsupported metadata type: " + str(kind))
        if not isinstance(names, list) or not names:
            raise ValueError("Provide a nonempty list of exact names")
        for name in names:
            if not isinstance(name, str) or not name.strip() or name != name.strip():
                raise ValueError("Invalid record name")
            pair = (kind, name)
            if pair not in pairs:
                pairs.append(pair)
    if len(pairs) > 250:
        raise ValueError("Capture limited to 250 explicitly selected records")
    return pairs


def _write(path, data):
    encoded = (json.dumps(data, ensure_ascii=False, sort_keys=True,
                          indent=2, default=str) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(encoded)
    return hashlib.sha256(encoded).hexdigest()


def _capture(pairs, private_dir, load):
    root = Path(tempfile.mkdtemp(prefix="merchant-review-", dir=private_dir))
    entries = []
    for index, (kind, name) in enumerate(pairs, 1):
        row = {"doctype": kind, "name": name}
        try:
            data = load(kind, name)
        except Exception as exc:
            # Do not echo exception text: it could include private metadata.
            row.update(status="failed", error_type=type(exc).__name__)
        else:
            if data is None:
                row["status"] = "missing"
            else:
                filename = f"{index:04d}.json"
                digest = _write(root / filename, data)
                row.update(status="captured", file=filename, sha256=digest)
        entries.append(row)
    _write(root / "manifest.json", {"format_version": 1, "records": entries})
    return {
        "review_directory": str(root),
        "requested": len(entries),
        "captured": sum(e["status"] == "captured" for e in entries),
        "missing": [e for e in entries if e["status"] == "missing"],
        "failed": [e for e in entries if e["status"] == "failed"],
    }


def capture_customizations(records):
    """Run through bench execute only, supplying explicit metadata names.

    Raw output may contain confidential code or defaults. It stays in a
    permission-restricted site-private directory outside the app repository.
    This function does not install hooks, modify records, or commit database writes.
    """
    pairs = _validate(records)
    import frappe

    def load(kind, name):
        try:
            return frappe.get_doc(kind, name).as_dict()
        except frappe.DoesNotExistError:
            return None

    private_dir = Path(frappe.get_site_path("private")).resolve()
    if not private_dir.is_dir():
        raise RuntimeError("Site private directory does not exist")
    return _capture(pairs, private_dir, load)
