"""Test-only call state and signed provider signaling storage.

Only call IDs scoped to our outgoing requests are exposed. No audio or video is
recorded. SDP is short-lived and must never be logged or exported.
"""
import hashlib
import json
import re
import time

from .routing import contact_key, event_key

ACTIVE=("starting","requested","uncertain","ending")
MAX_SDP=32000
MAX_ACTIVE_CALLS=3


def call_id(value):
    return isinstance(value,str) and bool(re.fullmatch(r"wacid\.[A-Za-z0-9_+/=-]{1,500}",value))


def audio_sdp(value):
    if not isinstance(value,str) or len(value)>MAX_SDP or not value.startswith("v=0"):
        return False
    if "\x00" in value:
        return False
    lines=value.splitlines()
    media=[line for line in lines if line.startswith("m=")]
    return (len(media)==1 and media[0].startswith("m=audio ") and
            "UDP/TLS/RTP/SAVPF" in media[0] and
            any(line.startswith("a=fingerprint:sha-256 ") for line in lines) and
            any(line.startswith("a=ice-ufrag:") for line in lines) and
            any(line.startswith("a=ice-pwd:") for line in lines) and
            any(re.match(r"a=rtpmap:\d+ opus/48000(?:/2)?$",line,re.I) for line in lines))


def initialize(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS test_calls (
          request_id TEXT PRIMARY KEY, merchant TEXT NOT NULL, phone_id TEXT NOT NULL,
          recipient TEXT NOT NULL, actor TEXT NOT NULL, offer_hash TEXT NOT NULL,
          created INTEGER NOT NULL, state TEXT NOT NULL, provider_id TEXT
        )""")
        # Replace the legacy single-call index without deleting existing sessions.
        db.execute("DROP INDEX IF EXISTS one_active_test_call")
        db.execute("""CREATE INDEX IF NOT EXISTS active_test_calls_by_phone
          ON test_calls(phone_id) WHERE state IN ('starting','requested','uncertain','ending')""")
        db.execute("""CREATE TRIGGER IF NOT EXISTS cap_active_test_calls_insert
          BEFORE INSERT ON test_calls WHEN NEW.state IN ('starting','requested','uncertain','ending')
          BEGIN
            SELECT RAISE(ABORT,'Call capacity reached') WHERE
              (SELECT COUNT(*) FROM test_calls WHERE phone_id=NEW.phone_id
               AND state IN ('starting','requested','uncertain','ending')) >= 3;
            SELECT RAISE(ABORT,'User already has an active call') WHERE EXISTS
              (SELECT 1 FROM test_calls WHERE phone_id=NEW.phone_id AND actor=NEW.actor
               AND state IN ('starting','requested','uncertain','ending'));
          END""")
        db.execute("""CREATE TABLE IF NOT EXISTS call_signals (
          signal_id TEXT PRIMARY KEY, phone_id TEXT NOT NULL, recipient TEXT NOT NULL,
          provider_id TEXT NOT NULL, state TEXT NOT NULL, stamp INTEGER NOT NULL,
          received INTEGER NOT NULL, callback TEXT, answer TEXT
        )""")


def check_capacity(db,phone,actor):
    rows=db.execute("""SELECT actor FROM test_calls WHERE phone_id=?
        AND state IN ('starting','requested','uncertain','ending')""",(phone,)).fetchall()
    if any(row[0]==actor for row in rows):
        raise ValueError("User already has an active call")
    if len(rows)>=MAX_ACTIVE_CALLS:
        raise ValueError("All three call slots are occupied")


def claim(db,request,merchant,phone,recipient,actor,offer,now=None):
    if not isinstance(request,str) or not re.fullmatch(r"[0-9a-f]{32}",request) or not audio_sdp(offer):
        raise ValueError("Invalid call request")
    initialize(db)
    now=int(time.time()) if now is None else now
    digest=hashlib.sha256(offer.encode()).hexdigest()
    db.execute("BEGIN IMMEDIATE")
    with db:
        existing=db.execute("""SELECT merchant,phone_id,recipient,actor,offer_hash,state
                               FROM test_calls WHERE request_id=?""",(request,)).fetchone()
        if existing:
            if existing[:5]!=(merchant,phone,recipient,actor,digest):
                raise ValueError("Call request identity conflict")
            return False,existing[5]
        check_capacity(db,phone,actor)
        db.execute("INSERT INTO test_calls VALUES(?,?,?,?,?,?,?,'starting',NULL)",
                   (request,merchant,phone,recipient,actor,digest,now))
    return True,"starting"


def result(db,request,state,provider=None):
    if state not in ("requested","rejected","uncertain","ended") or (provider and not call_id(provider)):
        raise ValueError("Invalid call result")
    with db:
        db.execute("""UPDATE test_calls SET state=?,provider_id=COALESCE(?,provider_id)
                      WHERE request_id=? AND state IN ('starting','requested','ending','uncertain')""",
                   (state,provider,request))


def normalize(payload,phone):
    """Called ONLY after the existing webhook signature has been verified."""
    out=[]
    for entry in payload.get("entry",[]):
        for change in entry.get("changes",[]):
            if change.get("field")!="calls":
                continue
            v=change.get("value") or {}
            if str(v.get("metadata",{}).get("phone_number_id",""))!=str(phone):
                continue
            for item in v.get("calls",[]):
                if item.get("direction")!="BUSINESS_INITIATED":
                    continue
                state={"connect":"answer","terminate":"ended"}.get(item.get("event"))
                session=item.get("session") or {}
                answer=session.get("sdp") if state=="answer" and session.get("sdp_type")=="answer" else None
                if state=="answer" and not audio_sdp(answer):
                    continue
                if state:
                    out.append((item,state,contact_key("WhatsApp",item.get("from")),answer))
            for item in v.get("statuses",[]):
                state={"RINGING":"ringing","ACCEPTED":"accepted","REJECTED":"ended"}.get(item.get("status"))
                if state and item.get("type")=="call":
                    out.append((item,state,contact_key("WhatsApp",item.get("recipient_id")),None))
    normalized=[]
    for item,state,recipient,answer in out:
        provider=item.get("id")
        stamp=str(item.get("timestamp") or "")
        cb=item.get("biz_opaque_callback_data")
        cb=cb if isinstance(cb,str) and re.fullmatch(r"[0-9a-f]{32}",cb) else None
        if call_id(provider) and recipient and re.fullmatch(r"\d{1,12}",stamp):
            normalized.append({"signal_id":event_key(phone,provider,state,stamp),
                "phone_id":str(phone),"recipient":recipient,"provider_id":provider,
                "state":state,"stamp":int(stamp),"callback":cb,"answer":answer})
    return normalized


def store(db,signals,now=None):
    initialize(db)
    now=int(time.time()) if now is None else now
    with db:
        for s in signals:
            if not 0<=now-s["stamp"]<=900:
                continue
            # Early answer may arrive before HTTP response. Only retain events for
            # a matching recent outgoing call/recipient; never attach inbound calls.
            row=db.execute("""SELECT request_id,provider_id FROM test_calls
              WHERE phone_id=? AND recipient=? AND created<=? AND created>=?
              AND (provider_id=? OR (provider_id IS NULL AND request_id=?)
                   )
              ORDER BY (provider_id IS NOT NULL) DESC, created DESC LIMIT 1""",
                (s["phone_id"],s["recipient"],s["stamp"],now-900,s["provider_id"],s["callback"])).fetchone()
            if not row:
                continue
            db.execute("""INSERT INTO call_signals VALUES(?,?,?,?,?,?,?,?,?)
              ON CONFLICT(signal_id) DO NOTHING""",(s["signal_id"],s["phone_id"],s["recipient"],
              s["provider_id"],s["state"],s["stamp"],now,s["callback"],s["answer"]))
            if row[1] is None and s["callback"]==row[0]:
                db.execute("UPDATE test_calls SET provider_id=? WHERE request_id=? AND provider_id IS NULL",(s["provider_id"],row[0]))
            if s["state"]=="ended":
                db.execute("UPDATE test_calls SET state='ended' WHERE request_id=? AND provider_id=?",(row[0],s["provider_id"]))
                db.execute("UPDATE call_signals SET answer=NULL WHERE phone_id=? AND provider_id=?",(s["phone_id"],s["provider_id"]))
        db.execute("UPDATE call_signals SET answer=NULL WHERE received<?",(now-180,))
        db.execute("DELETE FROM call_signals WHERE received<?",(now-86400,))


def view(db,request,actor,now=None):
    initialize(db)
    now=int(time.time()) if now is None else now
    row=db.execute("""SELECT merchant,phone_id,recipient,state,provider_id,created FROM test_calls
                      WHERE request_id=? AND actor=?""",(request,actor)).fetchone()
    if not row:
        return None
    merchant,phone,recipient,state,provider,created=row
    data={"state":state,"merchant":merchant,"phone_id":phone,"recipient":recipient,
          "provider_id":provider,"answer":None}
    if not provider or state in ("ended","rejected"):
        return data
    events=db.execute("""SELECT state,answer,received FROM call_signals WHERE phone_id=?
      AND recipient=? AND provider_id=? AND stamp>=? ORDER BY stamp DESC""",(phone,recipient,provider,created)).fetchall()
    states={r[0] for r in events}
    if "ended" in states:
        data["state"]="ended"
    elif "accepted" in states:
        data["state"]="accepted"
    elif "ringing" in states:
        data["state"]="ringing"
    if data["state"]!="ended" and now-created<=180:
        data["answer"]=next((r[1] for r in events if r[0]=="answer" and r[1] and now-r[2]<=180),None)
    return data


def renew_lease(db,request,actor,now=None):
    initialize(db)
    now=int(time.time()) if now is None else now
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS test_call_leases (
            request_id TEXT PRIMARY KEY,expires INTEGER NOT NULL)""")
        # A session cannot extend beyond ten minutes. Expired leases cannot revive.
        row=db.execute("SELECT created FROM test_calls WHERE request_id=? AND actor=? AND state='requested'",
                       (request,actor)).fetchone()
        if not row:
            return False
        end=min(now+45,row[0]+600)
        if end<=now:
            return False
        old=db.execute("SELECT expires FROM test_call_leases WHERE request_id=?",(request,)).fetchone()
        if old and old[0]<=now:
            return False
        db.execute("""INSERT INTO test_call_leases VALUES(?,?)
             ON CONFLICT(request_id) DO UPDATE SET expires=excluded.expires""",(request,end))
        return True


def expired_calls(db,now=None):
    initialize(db)
    now=int(time.time()) if now is None else now
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS test_call_leases (
            request_id TEXT PRIMARY KEY,expires INTEGER NOT NULL)""")
        # Cover interrupted initial setup: an unleased known call gets 60 seconds.
        db.execute("""INSERT OR IGNORE INTO test_call_leases
              SELECT request_id,created+60 FROM test_calls WHERE state='requested'""")
        return db.execute("""SELECT c.request_id,c.phone_id,c.provider_id FROM test_calls c
           JOIN test_call_leases l ON l.request_id=c.request_id
           WHERE c.state='requested' AND l.expires<=? AND c.provider_id IS NOT NULL""",(now,)).fetchall()
