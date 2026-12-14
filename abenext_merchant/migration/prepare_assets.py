"""Extract private review assets without changing live metadata or hooks."""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from .capture import _write

FIELDS = {
    "Custom HTML Block": {"html": "block.html", "script": "block.js", "style": "block.css"},
    "Workspace": {"content": "content.json"},
    "Report": {"query": "report.sql", "javascript": "report.js", "json": "report-config.json"},
    "Print Format": {"html": "print.html", "css": "print.css"},
    "Notification": {"message": "message.txt", "subject": "subject.txt",
                     "condition": "condition.txt", "value_changed": "value-changed.txt"},
}


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _save(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    return {"file": path.name, "bytes": len(data), "sha256": _digest(data)}


def _load(root):
    manifest_path = root / "manifest.json"
    if manifest_path.is_symlink():
        raise ValueError("Manifest symlink rejected")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("format_version") != 1:
        raise ValueError("Unsupported manifest format")
    records = []
    seen = set()
    for row in manifest["records"]:
        kind = row["doctype"]
        if kind not in FIELDS:
            continue
        if row["status"] != "captured":
            raise ValueError("Selected metadata was not captured")
        identity = (kind, row["name"])
        if identity in seen:
            raise ValueError("Duplicate record identity")
        seen.add(identity)
        if not re.fullmatch(r"[0-9]{4}\.json", row["file"]):
            raise ValueError("Invalid capture filename")
        path = root / row["file"]
        if path.is_symlink():
            raise ValueError("Capture symlink rejected")
        raw = path.read_bytes()
        if _digest(raw) != row["sha256"]:
            raise ValueError("Capture hash mismatch")
        doc = json.loads(raw)
        if (doc.get("doctype"), doc.get("name")) != identity:
            raise ValueError("Capture identity mismatch")
        assets = {}
        for field, filename in FIELDS[kind].items():
            value = doc.get(field)
            if value is None or value == "":
                continue
            if not isinstance(value, str):
                raise ValueError("Unexpected non-text asset field: " + field)
            # Preserve exact content, including trailing whitespace.
            assets[filename] = value.encode("utf-8")
        records.append((row, raw, doc, assets))
    if not records:
        raise ValueError("No supported metadata captured")
    return records


def _prepare(root, private_dir):
    records = _load(root)
    output = Path(tempfile.mkdtemp(prefix="merchant-assets-", dir=private_dir))
    summary = []
    for index, (row, raw, doc, assets) in enumerate(records, 1):
        folder = output / f"{index:04d}"
        folder.mkdir(mode=0o700)
        files = [_save(folder / "record.json", raw)]
        files.extend(_save(folder / name, data) for name, data in assets.items())
        item = {"doctype": row["doctype"], "name": row["name"],
                "folder": folder.name, "source_sha256": row["sha256"],
                "files": files, "activated": False}
        if row["doctype"] == "Notification":
            item["original_enabled"] = doc.get("enabled")
        summary.append(item)
    _write(output / "manifest.json", {"format_version": 1, "records": summary})
    return {"candidate_directory": str(output), "prepared": len(summary),
            "extracted_assets": sum(len(item["files"]) - 1 for item in summary),
            "activated": 0, "records": [
                {k: v for k, v in item.items() if k != "files"} for item in summary
            ]}


def _root(private_dir, review_name):
    if not isinstance(review_name, str) or not re.fullmatch(r"merchant-review-[A-Za-z0-9_-]+", review_name):
        raise ValueError("Use the capture directory basename")
    root = private_dir / review_name
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Invalid review directory")
    return root


def prepare_assets(review_name):
    """Bench-only: preserve exact metadata and extract private review assets."""
    import frappe
    private_dir = Path(frappe.get_site_path("private")).resolve()
    return _prepare(_root(private_dir, review_name), private_dir)


def verify_live_metadata(review_name):
    """Compare selected captured records with current live metadata, read-only."""
    import frappe
    private_dir = Path(frappe.get_site_path("private")).resolve()
    records = _load(_root(private_dir, review_name))
    results = []
    for row, raw, doc, assets in records:
        item = {"doctype": row["doctype"], "name": row["name"]}
        try:
            current = frappe.get_doc(row["doctype"], row["name"]).as_dict()
        except frappe.DoesNotExistError:
            item["status"] = "missing"
        else:
            # Use the capture serializer so date and datetime values compare consistently.
            encoded = (json.dumps(current, ensure_ascii=False, sort_keys=True,
                                  indent=2, default=str) + "\n").encode("utf-8")
            item["status"] = "unchanged" if _digest(encoded) == row["sha256"] else "changed"
        results.append(item)
    return {"checked": len(results), "unchanged": sum(r["status"] == "unchanged" for r in results),
            "records": results}
