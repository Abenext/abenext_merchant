"""Merchant-bound WhatsApp history and durable single-attempt outbound records."""
import json
import re
import time

from .inbox import receipt_state
from .routing import contact_key

WINDOW_SECONDS = 24 * 60 * 60


def registered_number(value):
    compact = re.sub(r"[ ()-]", "", str(value or "").strip())
    if not compact.startswith("+") and len(compact) < 11:
        return ""
    return contact_key("WhatsApp", compact)


def matching_merchants(rows, number):
    return {row["name"] for row in rows if number and number in {
        registered_number(row.get("cell_number")),
        registered_number(row.get("business_phone_number")),
    }}


def bind_messages(events, rows):
    """Do not attach past unmatched events to a new owner on replay."""
    for event in events:
        if event["type"] == "message":
            data = event["data"]
            matched = matching_merchants(rows, data.get("sender"))
            data["merchant"] = next(iter(matched)) if len(matched) == 1 else None
    return events


def initialize_outbox(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS outbound (
          request_id TEXT PRIMARY KEY, merchant TEXT NOT NULL, phone_id TEXT NOT NULL,
          recipient TEXT NOT NULL, actor TEXT NOT NULL, body TEXT NOT NULL,
          created INTEGER NOT NULL, state TEXT NOT NULL, provider_id TEXT
        )""")


def _incoming(db, merchant, phone_id, recipient, limit=100):
    rows = db.execute("""SELECT payload FROM events WHERE event_type='message'
      AND json_extract(payload,'$.merchant')=?
      AND json_extract(payload,'$.phone_id')=?
      AND json_extract(payload,'$.sender')=?
      ORDER BY rowid DESC LIMIT ?""", (merchant, phone_id, recipient, limit))
    return [json.loads(row[0]) for row in rows]


def window_open(db, merchant, phone_id, recipient, now=None):
    now = int(time.time()) if now is None else now
    latest = db.execute("""SELECT MAX(CAST(json_extract(payload,'$.timestamp') AS INTEGER))
      FROM events WHERE event_type='message'
      AND json_extract(payload,'$.merchant')=?
      AND json_extract(payload,'$.phone_id')=?
      AND json_extract(payload,'$.sender')=?
      AND CAST(json_extract(payload,'$.timestamp') AS INTEGER)<=?""",
                        (merchant, phone_id, recipient, now)).fetchone()[0]
    return isinstance(latest, int) and 0 <= now-latest < WINDOW_SECONDS


def claim_send(db, request_id, merchant, phone_id, recipient, actor, body, now):
    if not re.fullmatch(r"[0-9a-f]{32}", request_id or ""):
        raise ValueError("Invalid request identifier")
    if not isinstance(body, str) or not body.strip() or len(body) > 4096:
        raise ValueError("Invalid text message")
    initialize_outbox(db)
    with db:
        cursor = db.execute("""INSERT INTO outbound
          (request_id,merchant,phone_id,recipient,actor,body,created,state)
          VALUES(?,?,?,?,?,?,?,'sending') ON CONFLICT(request_id) DO NOTHING""",
          (request_id, merchant, phone_id, recipient, actor, body, now))
        if cursor.rowcount:
            return True, "sending"
        row = db.execute("""SELECT merchant,phone_id,recipient,actor,body,state
           FROM outbound WHERE request_id=?""", (request_id,)).fetchone()
        if row[:5] != (merchant,phone_id,recipient,actor,body):
            raise ValueError("Request identity conflict")
        return False, row[5]


def finish_send(db, request_id, state, provider_id=None):
    if state not in {"accepted", "uncertain", "rejected"}:
        raise ValueError("Invalid outbound state")
    with db:
        db.execute("""UPDATE outbound SET state=?,provider_id=?
                      WHERE request_id=? AND state='sending'""",
                   (state, provider_id, request_id))


def history(db, merchant, phone_id, recipient, limit=50):
    initialize_outbox(db)
    limit = max(1, min(100, int(limit)))
    result = [{"direction":"Received", "body":m.get("body") or "",
               "kind":m.get("kind"),"timestamp":m.get("timestamp"),"status":None,
               "media_event":m.get("idempotency_key") if m.get("media") else None}
              for m in _incoming(db,merchant,phone_id,recipient,limit)]
    rows = db.execute("""SELECT body,created,state,provider_id FROM outbound
        WHERE merchant=? AND phone_id=? AND recipient=? ORDER BY created DESC LIMIT ?""",
                      (merchant, phone_id, recipient, limit))
    for body, created, state, provider_id in rows:
        receipts = []
        if provider_id:
            matches = db.execute("""SELECT payload FROM events WHERE event_type='status'
              AND json_extract(payload,'$.source_id')=?
              AND json_extract(payload,'$.recipient')=?
              AND json_extract(payload,'$.phone_id')=?""", (provider_id, recipient, phone_id))
            receipts = [json.loads(row[0]) for row in matches]
        result.append({"direction":"Sent","body":body,"kind":"text","timestamp":created,
                       "status":receipt_state(receipts) or state})
    return sorted(result, key=lambda r:r["timestamp"] or 0)[-limit:]


def opted_out(db, merchant, phone_id, recipient):
    """Latest verified STOP/START is authoritative, including before worker processing."""
    row=db.execute("""SELECT LOWER(TRIM(json_extract(payload,'$.body'))) FROM events
      WHERE event_type='message' AND json_extract(payload,'$.merchant')=?
      AND json_extract(payload,'$.phone_id')=? AND json_extract(payload,'$.sender')=?
      AND LOWER(TRIM(json_extract(payload,'$.body'))) IN ('stop','start')
      AND json_extract(payload,'$.kind')='text'
      AND CAST(json_extract(payload,'$.timestamp') AS INTEGER)>0
      AND CAST(json_extract(payload,'$.timestamp') AS INTEGER)<=?
      ORDER BY CAST(json_extract(payload,'$.timestamp') AS INTEGER) DESC,rowid DESC LIMIT 1""",
      (merchant,phone_id,recipient,int(time.time()))).fetchone()
    return bool(row and row[0]=="stop")


def call_test_recipients(conf):
    """Explicit test allowlist; legacy single recipient remains supported."""
    values=conf.get("merchant_whatsapp_call_test_recipients", [])
    if not isinstance(values,(list,tuple)) or len(values)>3:
        return set()
    if not values:
        values=[conf.get("merchant_whatsapp_call_test_recipient")]
    return {number for value in values if (number:=registered_number(value))}
