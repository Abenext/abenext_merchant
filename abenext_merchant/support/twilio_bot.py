"""Opt-in test-only WhatsApp reply worker. No automatic task insertion."""
import hashlib
import time
from . import twilio_pilot as p,twilio_support as s


def claim(db,c,merchant,actor,now=None):
    now=int(time.time()) if now is None else now
    s.initialize_queue(db)
    # Same write transaction as the normal outbox, preventing two workers from
    # replying to the same event or competing with an already claimed send.
    with db:
        db.execute("BEGIN IMMEDIATE")
        info=s.suggestion(db,c,merchant,now)
        sid=info.get("message_id","")
        if not p.SM.fullmatch(sid):
            return {"status":"idle"}
        row=db.execute("""SELECT stamp FROM messages WHERE scope=? AND id=? AND merchant=?
            AND recipient=? AND channel='whatsapp' AND direction='Received'""",
            (p.scope(c),sid,merchant,c["test_recipient"])).fetchone()
        if not row or not 0<=now-row[0]<=300:
            return {"status":"stale"}
        if db.execute("""SELECT 1 FROM messages WHERE scope=? AND merchant=? AND recipient=?
            AND channel='whatsapp' AND direction='Sent' AND state IN ('sending','uncertain')""",
            (p.scope(c),merchant,c["test_recipient"])).fetchone():
            return {"status":"held"}
        queued=s.queue_review(db,c,merchant,info,now)
        reply=info.get("reply")
        if not reply:
            return {"status":"review" if queued else "idle"}
        if reply not in {s.MENU,s.ASK,s.CALLBACK,s.HUMAN}:
            raise ValueError("Unapproved bot reply")
        request=hashlib.sha256(("twilio-support-bot\0"+p.scope(c)+"\0"+sid).encode()).hexdigest()[:32]
        if db.execute("SELECT 1 FROM messages WHERE scope=? AND id=?",
                      (p.scope(c),request)).fetchone():
            return {"status":"duplicate"}
        db.execute("""INSERT INTO messages VALUES(?,?,?,?,?,'Sent',?,?,?,'sending',NULL)""",
            (p.scope(c),request,merchant,c["test_recipient"],"whatsapp",actor,now,reply))
        return {"status":"claimed","request":request,"reply":reply,"source":sid}


def run(db,c,merchant,actor,transport,allowed,now=None):
    if not allowed():
        return {"status":"disabled"}
    result=claim(db,c,merchant,actor,now)
    if result["status"]!="claimed":
        return {"status":result["status"]}
    request=result["request"]
    # Recheck current flags, operator permissions and opt-out after the durable
    # claim. A tiny network dispatch race remains; no automatic retries.
    if not allowed() or not p.can_send(db,c,merchant,"whatsapp",now):
        p.finish_message(db,c,request,"rejected")
        return {"status":"blocked"}
    try:
        state,provider=transport(c,"whatsapp",result["reply"])
        p.finish_message(db,c,request,state,provider)
    except Exception:
        p.finish_message(db,c,request,"uncertain")
        state="uncertain"
    return {"status":state}


def tick():
    """Bench-only; shared cron calls this only when the old WA worker is off."""
    import frappe
    from . import twilio_api as api
    if frappe.session.user!="Administrator":
        raise PermissionError("Administrator required")
    if not all(api.enabled(key) for key in ("whatsapp","support_menu","bot")):
        return {"enabled":False,"status":"disabled"}
    if any(frappe.conf.get("merchant_whatsapp_"+key+"_enabled") in (1,"1",True)
           for key in ("worker","send","bot_execute")):
        return {"enabled":False,"status":"legacy_conflict"}
    c=api.config()
    if not p.configured(c,"whatsapp"):
        return {"enabled":False,"status":"unconfigured"}
    actor=c["test_user"]
    merchant=api.binding(c,actor,True)
    if not merchant:
        return {"enabled":False,"status":"unmatched"}
    def allowed():
        return (all(api.enabled(key) for key in ("whatsapp","support_menu","bot"))
            and not any(frappe.conf.get("merchant_whatsapp_"+key+"_enabled") in (1,"1",True)
                        for key in ("worker","send","bot_execute"))
            and api.config()==c and api.binding(c,actor,True)==merchant)
    with p.store(api.private()) as db:
        result=run(db,c,merchant,actor,api.transport,allowed)
    return dict(result,enabled=True)
