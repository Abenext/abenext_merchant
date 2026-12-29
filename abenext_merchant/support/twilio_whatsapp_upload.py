"""Bounded private media staging for provider retrieval; tokens are bearer secrets."""
import hashlib
import secrets
import time
from .twilio_whatsapp_store import scope

TTL = 600
MAX_BYTES = 10 * 1024 * 1024
MAX_PENDING = 10

def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS outgoing_media_stage (
        token_hash TEXT PRIMARY KEY, scope TEXT NOT NULL, merchant TEXT NOT NULL,
        recipient TEXT NOT NULL, request_id TEXT NOT NULL, mime TEXT NOT NULL,
        expires INTEGER NOT NULL, data BLOB NOT NULL)""")
    db.commit()

def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()

def stage(db,c,merchant,request_id,mime,data,now=None):
    now=int(time.time()) if now is None else now
    if not data or len(data)>MAX_BYTES:
        raise ValueError("Attachment size invalid")
    initialize(db)
    token=secrets.token_urlsafe(32)
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM outgoing_media_stage WHERE expires<=?",(now,))
        if db.execute("SELECT COUNT(*) FROM outgoing_media_stage").fetchone()[0]>=MAX_PENDING:
            raise ValueError("Media staging capacity reached")
        db.execute("INSERT INTO outgoing_media_stage VALUES(?,?,?,?,?,?,?,?)",
                   (digest(token),scope(c),merchant,c["test_recipient"],request_id,mime,now+TTL,data))
    return token

def retrieve(db,c,token,merchant,now=None):
    import re
    if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
        return None
    now=int(time.time()) if now is None else now
    initialize(db)
    row=db.execute("""SELECT s.mime,s.data FROM outgoing_media_stage s
        JOIN messages m ON m.scope=s.scope AND m.id=s.request_id
        AND m.merchant=s.merchant AND m.recipient=s.recipient
        WHERE s.token_hash=? AND s.scope=? AND s.merchant=? AND s.recipient=?
        AND s.expires>? AND m.channel='whatsapp' AND m.direction='Sent'
        AND m.state NOT IN ('rejected','failed','undelivered')""",
        (digest(token),scope(c),merchant,c["test_recipient"],now)).fetchone()
    return row

def purge(db,now=None):
    initialize(db)
    with db:
        return db.execute("DELETE FROM outgoing_media_stage WHERE expires<=?",
                          (int(time.time()) if now is None else now,)).rowcount
