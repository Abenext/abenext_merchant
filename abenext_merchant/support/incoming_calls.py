"""Verified, merchant-scoped incoming test calls. No auto-answer."""
import hashlib
import re
import time
from .routing import event_key,contact_key
from .chat_store import matching_merchants
from .call_signals import initialize as init_calls, audio_sdp, call_id


def initialize(db):
    init_calls(db)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS incoming_test_calls (
          id TEXT PRIMARY KEY, phone TEXT NOT NULL, provider TEXT NOT NULL,
          recipient TEXT NOT NULL, merchant TEXT, stamp INTEGER NOT NULL,
          state TEXT NOT NULL, offer TEXT, request TEXT, answer_hash TEXT)""")


def ingest(db,payload,phone,test,merchants,now=None):
    """Only invoke after signature verification; bind at receipt, not on replay."""
    initialize(db)
    now=int(time.time()) if now is None else now
    for entry in payload.get("entry",[]):
        for change in entry.get("changes",[]):
            if change.get("field")!="calls":
                continue
            value=change.get("value") or {}
            if str(value.get("metadata",{}).get("phone_number_id"))!=str(phone):
                continue
            for item in value.get("calls",[]):
                provider=item.get("id")
                sender=contact_key("WhatsApp",item.get("from"))
                stamp=str(item.get("timestamp") or "")
                if not call_id(provider) or sender!=test or not re.fullmatch(r"[0-9]{1,12}",stamp):
                    continue
                stamp=int(stamp)
                if not 0<=now-stamp<=120:
                    continue
                direction=item.get("direction")
                session=item.get("session") or {}
                key=event_key("incoming-call",phone,provider)
                with db:
                    if item.get("event")=="terminate" and direction=="USER_INITIATED":
                        # Keep tombstone even if terminate arrived before connect.
                        db.execute("""INSERT INTO incoming_test_calls
                          (id,phone,provider,recipient,stamp,state) VALUES(?,?,?,?,?,'ended')
                          ON CONFLICT(id) DO UPDATE SET state='ended',offer=NULL""",
                          (key,str(phone),provider,sender,stamp))
                        db.execute("UPDATE test_calls SET state='ended' WHERE phone_id=? AND provider_id=? AND recipient=?",
                                   (str(phone),provider,sender))
                    elif (item.get("event")=="connect" and direction in (None,"USER_INITIATED")
                        and session.get("sdp_type")=="offer" and audio_sdp(session.get("sdp"))):
                        matches=matching_merchants(merchants,sender)
                        merchant=next(iter(matches)) if len(matches)==1 else None
                        db.execute("""INSERT INTO incoming_test_calls
                          (id,phone,provider,recipient,merchant,stamp,state,offer)
                          VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING""",
                          (key,str(phone),provider,sender,merchant,stamp,"ringing" if merchant else "ignored",
                           session["sdp"] if merchant else None))
    with db:
        db.execute("UPDATE incoming_test_calls SET state='expired',offer=NULL WHERE state='ringing' AND stamp<?",(now-25,))
        db.execute("UPDATE incoming_test_calls SET offer=NULL WHERE stamp<?",(now-120,))


def ringing(db,merchant,phone,recipient,now=None):
    initialize(db)
    now=int(time.time()) if now is None else now
    row=db.execute("""SELECT id,stamp FROM incoming_test_calls WHERE merchant=? AND phone=?
        AND recipient=? AND state='ringing' AND offer IS NOT NULL AND stamp BETWEEN ? AND ?
        ORDER BY stamp DESC LIMIT 1""",(merchant,phone,recipient,now-25,now)).fetchone()
    return {"id":row[0],"expires":row[1]+25} if row else None


def get_offer(db,key,merchant,phone,recipient,now=None):
    initialize(db)
    now=int(time.time()) if now is None else now
    row=db.execute("""SELECT offer FROM incoming_test_calls WHERE id=? AND merchant=? AND phone=?
        AND recipient=? AND state='ringing' AND stamp BETWEEN ? AND ?""",
        (key,merchant,phone,recipient,now-25,now)).fetchone()
    return row[0] if row else None


def reserve(db,key,merchant,phone,recipient,actor,request,answer,now=None):
    """Atomic incoming acceptance and shared outgoing-call slot reservation."""
    if not re.fullmatch(r"[0-9a-f]{32}",request or "") or not audio_sdp(answer):
        raise ValueError("Invalid answer")
    initialize(db)
    now=int(time.time()) if now is None else now
    digest=hashlib.sha256(answer.encode()).hexdigest()
    db.execute("BEGIN IMMEDIATE")
    try:
        row=db.execute("""SELECT provider FROM incoming_test_calls WHERE id=? AND merchant=?
             AND phone=? AND recipient=? AND state='ringing' AND stamp BETWEEN ? AND ?""",
             (key,merchant,phone,recipient,now-25,now)).fetchone()
        if not row or db.execute("""SELECT 1 FROM test_calls WHERE phone_id=?
           AND state IN ('starting','requested','uncertain','ending')""",(phone,)).fetchone():
            raise ValueError("Call unavailable")
        db.execute("INSERT INTO test_calls VALUES(?,?,?,?,?,?,?,'starting',?)",
                   (request,merchant,phone,recipient,actor,digest,now,row[0]))
        db.execute("""UPDATE incoming_test_calls SET state='pre_accepting',request=?,answer_hash=?,offer=NULL
                      WHERE id=?""",(request,digest,key))
        db.commit()
        return row[0]
    except Exception:
        db.rollback()
        raise


def transition(db,key,old,new):
    with db:
        return db.execute("UPDATE incoming_test_calls SET state=?,offer=NULL WHERE id=? AND state=?",
                          (new,key,old)).rowcount==1


def reserve_reject(db,key,merchant,phone,recipient,now=None):
    initialize(db)
    now=int(time.time()) if now is None else now
    db.execute("BEGIN IMMEDIATE")
    try:
        row=db.execute("""SELECT provider FROM incoming_test_calls WHERE id=? AND merchant=? AND phone=?
          AND recipient=? AND state='ringing' AND stamp BETWEEN ? AND ?""",
          (key,merchant,phone,recipient,now-25,now)).fetchone()
        if not row:
            db.rollback()
            return None
        db.execute("UPDATE incoming_test_calls SET state='rejecting',offer=NULL WHERE id=?",(key,))
        db.commit()
        return row[0]
    except Exception:
        db.rollback()
        raise

def notification_target(rows,test):
    """Return a merchant only when the configured test caller maps uniquely."""
    matches=matching_merchants(rows,test)
    return next(iter(matches)) if len(matches)==1 else None

def pending_call(db,phone,recipient,now=None):
    """Return one active call for the configured test number; ambiguity fails closed."""
    initialize(db)
    now=int(time.time()) if now is None else now
    rows=db.execute("""SELECT id,merchant,stamp FROM incoming_test_calls
        WHERE phone=? AND recipient=? AND merchant IS NOT NULL AND state='ringing'
        AND offer IS NOT NULL AND stamp BETWEEN ? AND ? ORDER BY stamp DESC LIMIT 2
        """,(phone,recipient,now-25,now)).fetchall()
    if len(rows)!=1:
        return None
    key,merchant,stamp=rows[0]
    return {"id":key,"merchant":merchant,"expires":stamp+25}
