"""Site-private durable inbox. No automatic task creation or sending."""
import hashlib
import hmac
import json
import os
import re
import sqlite3
from pathlib import Path

from .routing import contact_key, event_key
from .whatsapp import parse_webhook, MAX_BODY

STATES = {"sent", "delivered", "read", "failed"}


def signed_events(raw, signature, secret, phone_id):
    messages = parse_webhook(raw, signature, secret, phone_id)
    payload = json.loads(raw)
    events = []
    for message in messages:
        events.append({"key": message["idempotency_key"], "type": "message", "data": message})
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            if change.get("field") != "messages":
                continue
            value = change.get("value", {})
            if str(value.get("metadata", {}).get("phone_number_id", "")) != str(phone_id):
                raise ValueError("Unexpected business phone number")
            for status in value.get("statuses", []):
                source = status.get("id")
                state = status.get("status")
                timestamp = str(status.get("timestamp") or "")
                recipient = contact_key("WhatsApp", status.get("recipient_id"))
                if not isinstance(source, str) or not source or len(source) > 512 or not recipient:
                    raise ValueError("Invalid delivery identity")
                if state not in STATES:
                    continue
                if not re.fullmatch(r"[0-9]{1,12}", timestamp):
                    raise ValueError("Invalid status timestamp")
                events.append({"key": event_key("WhatsApp", phone_id, source, state, timestamp),
                               "type": "status", "data": {"source_id": source, "status": state,
                               "timestamp": int(timestamp), "recipient": recipient, "phone_id": str(phone_id)}})
    return events


def open_store(private_dir):
    """Local single-host storage; keep outside public assets and back up securely."""
    root = Path(private_dir).resolve()
    folder = root / "merchant-whatsapp"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or not folder.is_dir() or folder.stat().st_mode & 0o077:
        raise ValueError("Unsafe inbox directory")
    path = folder / "inbox.sqlite3"
    if path.is_symlink():
        raise ValueError("Unsafe inbox file")
    fd = os.open(path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    os.close(fd)
    if not path.is_file() or path.stat().st_mode & 0o077:
        raise ValueError("Unsafe inbox permissions")
    db = sqlite3.connect(path, timeout=15)
    try:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("""CREATE TABLE IF NOT EXISTS events (
            event_key TEXT PRIMARY KEY, event_type TEXT NOT NULL,
            payload TEXT NOT NULL, received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            state TEXT NOT NULL DEFAULT 'pending'
        )""")
        db.commit()
        return db
    except Exception:
        db.close()
        raise


def store_events(db, events):
    """All-or-nothing intake. Retried delivery is a no-op across processes."""
    inserted = 0
    with db:
        for event in events:
            cur = db.execute(
                "INSERT INTO events(event_key,event_type,payload) VALUES(?,?,?) "
                "ON CONFLICT(event_key) DO NOTHING",
                (event["key"], event["type"], json.dumps(event["data"], ensure_ascii=False)))
            inserted += cur.rowcount
    return {"received": len(events), "inserted": inserted, "duplicates": len(events)-inserted}


def receipt_state(events):
    """Never regress a delivered/read receipt when older notifications arrive."""
    states = [e for e in events if e.get("status") in STATES]
    if not states:
        return None
    for state in ("read", "delivered"):
        if any(e["status"] == state for e in states):
            return state
    return max(states, key=lambda e: (e["timestamp"], e["status"] == "failed"))["status"]
