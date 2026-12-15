"""Opt-in support menu and explicit reviewed task drafts.

No automatic sends, task inserts, privilege elevation or legacy guard bypass.
Suggestions are derived only from the verified, scoped, recent inbound thread.
"""
import time
from . import twilio_pilot as p

MENU="Welcome to AriPay Support.\n1. Report an issue\n2. Request a callback\n3. Speak to our support team\nReply STOP to opt out."
ASK="Please describe the issue. Do not include card numbers, passwords, PINs or banking details."
CALLBACK="Please share a suitable callback time and your time zone. Do not send sensitive account information."
HUMAN="A support agent can review your request. Please describe how we can help."


def suggestion(db,c,merchant,now=None):
    now=int(time.time()) if now is None else now
    if not p.can_send(db,c,merchant,"whatsapp",now):
        return {}
    rows=db.execute("""SELECT id,direction,body,stamp,state FROM messages WHERE scope=?
        AND merchant=? AND recipient=? AND channel='whatsapp' AND stamp>? AND stamp<=?
        ORDER BY stamp DESC,rowid DESC LIMIT 3""",
        (p.scope(c),merchant,c["test_recipient"],now-86400,now)).fetchall()
    if not rows or rows[0][1]!="Received":
        return {}
    sid,_,body,stamp,state=rows[0]
    if not p.SM.fullmatch(sid) or state!="received":
        return {}
    command=body.strip().lower()
    result={"message_id":sid}
    if command in {"hi","hello","hey","menu","start"}:
        return dict(result,reply=MENU)
    if len(rows)>1 and rows[1][1]=="Sent" and rows[1][2]==MENU:
        if command=="1":
            return dict(result,reply=ASK)
        if command=="2":
            return dict(result,reply=CALLBACK,task_subject="Customer requested a callback")
        if command=="3":
            return dict(result,reply=HUMAN,task_subject="Customer requested support")
    if len(rows)>1 and rows[1][1]=="Sent" and rows[1][2] in {ASK,CALLBACK,HUMAN}:
        if command not in {"stop","start","unstop"} and body.strip() and not body.startswith("[Media received"):
            subject={ASK:"Customer reported an issue",CALLBACK:"Customer callback request",HUMAN:"Customer support request"}[rows[1][2]]
            # Do not automatically copy untrusted or potentially sensitive message content into tasks.
            return dict(result,task_subject=subject)
    return {}


def draft(db,c,merchant,message_id,now=None):
    result=suggestion(db,c,merchant,now)
    if result.get("message_id")!=message_id or not result.get("task_subject"):
        raise ValueError("No current verified support request")
    return {"subject":result["task_subject"]}
