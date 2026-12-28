"""Pure Twilio pilot authorization, durable records and TwiML generation."""
import contextlib
import hashlib
import os
import re
import secrets
import sqlite3
import stat
import time
from xml.etree.ElementTree import Element,SubElement,tostring
from .twilio_provider import config_dir,valid_config,NUMBER

API="abenext_merchant.support.twilio_whatsapp_chat."
CA=re.compile(r"CA[0-9a-fA-F]{32}")
SM=re.compile(r"(?:SM|MM)[0-9a-fA-F]{32}")
SK=re.compile(r"SK[0-9a-fA-F]{32}")
AP=re.compile(r"AP[0-9a-fA-F]{32}")
REQUEST=re.compile(r"[0-9a-f]{32}")
ORIGIN=re.compile(r"https://[A-Za-z0-9.-]+")
TERMINAL={"completed","busy","failed","no-answer","canceled"}
CALL_STATES=TERMINAL|{"queued","initiated","ringing","in-progress"}
MSG_RANK={"sending":0,"accepted":1,"queued":2,"sending_provider":3,"sent":4,
          "failed":5,"undelivered":5,"delivered":6,"read":7,"rejected":5,"uncertain":0}


def normalize(value):
    raw=re.sub(r"[ ()-]","",str(value or "").strip())
    if not raw.startswith("+") and len(raw)>=11:
        raw="+"+raw
    return raw if NUMBER.fullmatch(raw) else ""


def identity(account,user):
    return "ari_"+hashlib.sha256((account+"\0"+user).encode()).hexdigest()[:40]


def configured(c,channel):
    if not valid_config(c) or not NUMBER.fullmatch(c.get("test_recipient","")) or not c.get("test_user"):
        return False
    if not ORIGIN.fullmatch(c.get("public_origin","")) or not NUMBER.fullmatch(c.get("business_number","")):
        return False
    if not c.get("phone_number_sid") or c["business_number"]==c["test_recipient"]:
        return False
    if channel=="voice":
        return bool(SK.fullmatch(c.get("api_key_sid","")) and AP.fullmatch(c.get("twiml_app_sid",""))
                    and isinstance(c.get("api_key_secret"),str) and 20<=len(c["api_key_secret"])<=128)
    if channel=="whatsapp":
        return c.get("whatsapp_sender")==c["business_number"]
    return channel=="sms"


def callback(c,method):
    if not ORIGIN.fullmatch(c.get("public_origin","")) or method not in {"voice","call_done","message","message_status"}:
        raise ValueError("Invalid webhook configuration")
    return c["public_origin"]+"/api/method/"+API+method


def scope(c):
    return c["account_sid"]+":"+c["business_number"]


@contextlib.contextmanager
def store(private):
    folder=config_dir(private,True)
    path=folder/"whatsapp-chat-pilot.sqlite3"
    fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077:
            raise ValueError("Unsafe Twilio database")
    finally:
        os.close(fd)
    db=sqlite3.connect(path,timeout=15)
    try:
        db.execute("PRAGMA synchronous=FULL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS dial_ticket (
           ticket TEXT PRIMARY KEY, scope TEXT NOT NULL, merchant TEXT NOT NULL,
           recipient TEXT NOT NULL, actor TEXT NOT NULL, identity TEXT NOT NULL,
           expires INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS calls (
           scope TEXT NOT NULL, sid TEXT NOT NULL, merchant TEXT NOT NULL,
           recipient TEXT NOT NULL, direction TEXT NOT NULL, actor TEXT NOT NULL,
           stamp INTEGER NOT NULL, state TEXT NOT NULL, duration INTEGER,
           PRIMARY KEY(scope,sid));
        CREATE TABLE IF NOT EXISTS messages (
           scope TEXT NOT NULL, id TEXT NOT NULL, merchant TEXT NOT NULL,
           recipient TEXT NOT NULL, channel TEXT NOT NULL, direction TEXT NOT NULL,
           actor TEXT NOT NULL, stamp INTEGER NOT NULL, body TEXT NOT NULL,
           state TEXT NOT NULL, provider TEXT, PRIMARY KEY(scope,id));
        CREATE UNIQUE INDEX IF NOT EXISTS twilio_provider_message
          ON messages(scope,provider) WHERE provider IS NOT NULL;
        CREATE INDEX IF NOT EXISTS twilio_message_thread
          ON messages(scope,merchant,recipient,channel,stamp);
        """)
        yield db
    finally:
        db.close()


def issue_ticket(db,c,merchant,actor,now=None):
    now=int(time.time()) if now is None else now
    ticket=secrets.token_hex(32)
    with db:
        db.execute("DELETE FROM dial_ticket WHERE expires<?",(now-300,))
        db.execute("INSERT INTO dial_ticket VALUES(?,?,?,?,?,?,?,0)",
                   (ticket,scope(c),merchant,c["test_recipient"],actor,identity(c["account_sid"],actor),now+60))
    return ticket


def claim_call(db,c,params,merchant,actor,direction,now=None):
    now=int(time.time()) if now is None else now
    sid=params.get("CallSid","")
    if not CA.fullmatch(sid):
        return False
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM calls WHERE scope=? AND sid=?",(scope(c),sid)).fetchone():
            return False
        # Hold one live pilot call per account/number. Unknown calls require operator review.
        if db.execute("SELECT 1 FROM calls WHERE scope=? AND state NOT IN ('completed','busy','failed','no-answer','canceled')",
                      (scope(c),)).fetchone():
            return False
        if direction=="Outgoing":
            ticket=params.get("Ticket","")
            if not re.fullmatch(r"[0-9a-f]{64}",ticket):
                return False
            changed=db.execute("""UPDATE dial_ticket SET used=1 WHERE ticket=? AND scope=? AND merchant=?
                AND recipient=? AND actor=? AND identity=? AND expires>=? AND used=0""",
                (ticket,scope(c),merchant,c["test_recipient"],actor,
                 identity(c["account_sid"],actor),now)).rowcount
            if not changed:
                return False
        db.execute("INSERT INTO calls VALUES(?,?,?,?,?,?,?,?,NULL)",
                   (scope(c),sid,merchant,c["test_recipient"],direction,actor,now,"initiated"))
        return True


def voice_xml(c=None,direction=None,actor=None):
    response=Element("Response")
    if direction not in {"Incoming","Outgoing"}:
        SubElement(response,"Reject",{"reason":"busy"})
    else:
        attrs={"action":callback(c,"call_done"),"method":"POST",
               "answerOnBridge":"true","timeout":"20","timeLimit":"300"}
        if direction=="Outgoing":
            attrs["callerId"]=c["business_number"]
        dial=SubElement(response,"Dial",attrs)
        SubElement(dial,"Number" if direction=="Outgoing" else "Client").text=(
            c["test_recipient"] if direction=="Outgoing" else identity(c["account_sid"],actor))
    return tostring(response,encoding="unicode")


def complete_call(db,c,sid,state,duration):
    if not CA.fullmatch(sid or "") or state not in TERMINAL:
        return False
    try:
        duration=int(duration) if duration not in (None,"") else None
        if duration is not None and not 0<=duration<=86400:
            return False
    except (ValueError,TypeError):
        return False
    with db:
        return db.execute("""UPDATE calls SET state=?,duration=? WHERE scope=? AND sid=?
            AND state NOT IN ('completed','busy','failed','no-answer','canceled')""",
            (state,duration,scope(c),sid)).rowcount==1


def channel_address(channel,number):
    return ("whatsapp:" if channel=="whatsapp" else "")+number


def inbound(db,c,merchant,channel,sid,body,stamp):
    if not SM.fullmatch(sid) or not isinstance(body,str) or len(body)>4096:
        raise ValueError("Invalid message")
    with db:
        return db.execute("""INSERT INTO messages VALUES(?,?,?,?,?,'Received','',?,?, 'received',?)
            ON CONFLICT(scope,id) DO NOTHING""",
            (scope(c),sid,merchant,c["test_recipient"],channel,stamp,body,sid)).rowcount==1


def can_send(db,c,merchant,channel,now=None):
    now=int(time.time()) if now is None else now
    args=(scope(c),merchant,c["test_recipient"],channel)
    last=db.execute("""SELECT MAX(stamp) FROM messages WHERE scope=? AND merchant=? AND recipient=?
        AND channel=? AND direction='Received' AND stamp<=?""",args+(now,)).fetchone()[0]
    # Both channels require a recent customer message in this pilot.
    if last is None or not 0<=now-last<86400:
        return False
    opt=db.execute("""SELECT LOWER(TRIM(body)) FROM messages WHERE scope=? AND merchant=? AND recipient=?
        AND channel=? AND direction='Received' AND LOWER(TRIM(body)) IN
        ('stop','stopall','unsubscribe','cancel','end','quit','start','unstop') AND stamp<=?
        ORDER BY stamp DESC,rowid DESC LIMIT 1""",args+(now,)).fetchone()
    return not opt or opt[0] in {"start","unstop"}


def claim_message(db,c,merchant,actor,channel,body,request,now=None):
    now=int(time.time()) if now is None else now
    if not REQUEST.fullmatch(request or "") or not isinstance(body,str) or not body.strip() or len(body)>1600:
        raise ValueError("Invalid message request")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT merchant,recipient,channel,actor,body,state FROM messages WHERE scope=? AND id=?",
                       (scope(c),request)).fetchone()
        if row:
            if row[:5]!=(merchant,c["test_recipient"],channel,actor,body):
                raise ValueError("Message request conflict")
            return False,row[5]
        if not can_send(db,c,merchant,channel,now):
            return False,"blocked"
        if db.execute("""SELECT 1 FROM messages WHERE scope=? AND merchant=? AND recipient=? AND channel=?
            AND direction='Sent' AND state IN ('sending','uncertain')""",
            (scope(c),merchant,c["test_recipient"],channel)).fetchone():
            return False,"held"
        db.execute("INSERT INTO messages VALUES(?,?,?,?,?,'Sent',?,?,?,'sending',NULL)",
            (scope(c),request,merchant,c["test_recipient"],channel,actor,now,body))
        return True,"sending"


def finish_message(db,c,request,state,provider=None):
    if state not in {"accepted","rejected","uncertain"} or (state=="accepted" and not SM.fullmatch(provider or "")):
        raise ValueError("Invalid send result")
    with db:
        db.execute("UPDATE messages SET state=?,provider=? WHERE scope=? AND id=? AND state='sending'",
                   (state,provider,scope(c),request))


def receipt(db,c,provider,channel,state):
    if not SM.fullmatch(provider or "") or state not in {"queued","sent","failed","undelivered","delivered","read"}:
        return False
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT state FROM messages WHERE scope=? AND provider=? AND channel=? AND direction='Sent'",
                       (scope(c),provider,channel)).fetchone()
        if not row or MSG_RANK[state]<=MSG_RANK.get(row[0],0):
            return False
        db.execute("UPDATE messages SET state=? WHERE scope=? AND provider=?",
                   (state,scope(c),provider))
        return True


def history(db,c,merchant,channel):
    args=(scope(c),merchant,c["test_recipient"])
    messages=db.execute("""SELECT direction,stamp,body,state FROM messages WHERE scope=? AND merchant=?
        AND recipient=? AND channel=? ORDER BY stamp DESC,rowid DESC LIMIT 50""",args+(channel,)).fetchall()
    calls=db.execute("""SELECT direction,stamp,state,duration FROM calls WHERE scope=? AND merchant=?
        AND recipient=? ORDER BY stamp DESC LIMIT 30""",args).fetchall()
    return {"messages":[dict(zip(("direction","timestamp","body","status"),r)) for r in reversed(messages)],
            "calls":[dict(zip(("direction","timestamp","status","duration"),r)) for r in calls]}


def verified_call(c,params,direction,fetch,now=None):
    """Check current provider identity and age; reject replayed old requests."""
    sid=params.get("CallSid","")
    if not CA.fullmatch(sid):
        return False
    from email.utils import parsedate_to_datetime
    now=int(time.time()) if now is None else now
    try:
        record=fetch(c["account_sid"]+"/Calls/"+sid,c)
        stamp=int(parsedate_to_datetime(record["date_created"]).timestamp())
        if (record.get("sid")!=sid or record.get("account_sid")!=c["account_sid"]
            or record.get("status") not in {"queued","ringing","in-progress"} or not 0<=now-stamp<=120):
            return False
        if direction=="Incoming":
            return record.get("from")==c["test_recipient"] and record.get("to")==c["business_number"]
        return record.get("from")=="client:"+identity(c["account_sid"],c["test_user"])
    except Exception:
        return False


def make_voice_token(c,actor):
    from twilio.jwt.access_token import AccessToken
    from twilio.jwt.access_token.grants import VoiceGrant
    token=AccessToken(c["account_sid"],c["api_key_sid"],c["api_key_secret"],
                      identity=identity(c["account_sid"],actor),ttl=300)
    token.add_grant(VoiceGrant(outgoing_application_sid=c["twiml_app_sid"],incoming_allow=True))
    jwt=token.to_jwt()
    return jwt.decode() if isinstance(jwt,bytes) else jwt


def validate_form(c,method,form,signature):
    from twilio.request_validator import RequestValidator
    if len(form)>150 or any(len(form.getlist(k))!=1 for k in form):
        return False
    return bool(form.get("AccountSid")==c["account_sid"]
        and RequestValidator(c["auth_token"]).validate(callback(c,method),form,signature))


def reconcile_calls(db,c,fetch,now=None):
    """Only provider-confirmed terminal parent calls release holds; no network writes."""
    now=int(time.time()) if now is None else now
    rows=db.execute("""SELECT sid FROM calls WHERE scope=? AND stamp<=?
        AND state NOT IN ('completed','busy','failed','no-answer','canceled') ORDER BY stamp LIMIT 20""",
        (scope(c),now-360)).fetchall()
    result={"checked":len(rows),"released":0,"held":0}
    for (sid,) in rows:
        try:
            if not CA.fullmatch(sid):
                raise ValueError("Invalid call")
            record=fetch(c["account_sid"]+"/Calls/"+sid,c)
            if record.get("sid")!=sid or record.get("account_sid")!=c["account_sid"]:
                raise ValueError("Call identity mismatch")
            if complete_call(db,c,sid,record.get("status"),None):
                result["released"]+=1
            else:
                result["held"]+=1
        except Exception:
            result["held"]+=1
    return result
