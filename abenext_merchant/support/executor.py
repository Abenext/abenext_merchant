"""Explicit gated single-host bot runner. No scheduler or public RPC.

Each verified inbox event is claimed once before side effects. Interrupted or
uncertain actions remain held for review, never retried automatically.
"""
import contextlib
import fcntl
import json
import os
import re
import time

from .automation import stage, acknowledge, initialize
from .chat_store import claim_send, finish_send, window_open, opted_out
from .inbox import open_store
from .routing import event_key
from .task_bridge import read_event, _matches, create_reviewed_task, _assignee


def enabled(conf,key):
    return conf.get("merchant_whatsapp_"+key+"_enabled") in (1,"1",True)


def setup(db):
    initialize(db)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS bot_execution (
          event_key TEXT PRIMARY KEY, state TEXT NOT NULL, updated INTEGER NOT NULL
        )""")


def claim(db,key,now):
    setup(db)
    with db:
        return db.execute("INSERT INTO bot_execution VALUES(?,'running',?) "
                          "ON CONFLICT(event_key) DO NOTHING",(key,now)).rowcount==1


def mark(db,key,state):
    if state not in {"done","review","uncertain"}:
        raise ValueError("Invalid execution state")
    with db:
        db.execute("UPDATE bot_execution SET state=?,updated=? WHERE event_key=? AND state='running'",
                   (state,int(time.time()),key))


def pending(db,limit):
    setup(db)
    return db.execute("""SELECT e.event_key FROM events e
      LEFT JOIN bot_execution x ON e.event_key=x.event_key
      LEFT JOIN support_plans p ON e.event_key=p.event_key
      WHERE e.event_type='message' AND x.event_key IS NULL AND p.event_key IS NULL
      ORDER BY e.rowid LIMIT ?""",(limit,)).fetchall()


def has_newer_stop(db,event):
    rows=db.execute("""SELECT payload FROM events WHERE event_type='message'
      AND json_extract(payload,'$.merchant')=? AND json_extract(payload,'$.phone_id')=?
      AND json_extract(payload,'$.sender')=? AND json_extract(payload,'$.timestamp')>=?
      ORDER BY CAST(json_extract(payload,'$.timestamp') AS INTEGER) DESC,rowid DESC""",
      (event["merchant"],event["phone_id"],event["sender"],event["timestamp"])).fetchall()
    for row in rows:
        body=str(json.loads(row[0]).get("body") or "").strip().lower()
        if body in {"stop","start"}:
            return body=="stop"
    return False


def _send(db,event,key,body,conf):
    from .chat_api import _transport
    if not enabled(conf,"send") or not enabled(conf,"chat"):
        return "review"
    now=int(time.time())
    if opted_out(db,event["merchant"],event["phone_id"],event["sender"]) or has_newer_stop(db,event) or not window_open(db,event["merchant"],event["phone_id"],event["sender"],now):
        return "review"
    version=str(conf.get("merchant_whatsapp_graph_version") or "")
    token=conf.get("merchant_whatsapp_access_token")
    if not re.fullmatch(r"v[0-9]{1,3}\.[0-9]{1,2}",version) or not isinstance(token,str) or not token:
        return "review"
    request=event_key("bot",key)[:32]
    new,state=claim_send(db,request,event["merchant"],event["phone_id"],event["sender"],"bot",body,now)
    if not new:
        return "uncertain"
    state,provider_id=_transport(event["phone_id"],version,token,event["sender"],body)
    finish_send(db,request,state,provider_id)
    return "done" if state=="accepted" else ("review" if state=="rejected" else "uncertain")


def execute_one(frappe,db,key):
    now=int(time.time())
    if not claim(db,key,now):
        return "held"
    try:
        event=read_event(db,key,frappe.conf.get("merchant_whatsapp_phone_number_id"))
        matches=_matches(frappe,event["sender"])
        if (len(matches)!=1 or event.get("merchant")!=matches[0].name
                or not matches[0].mid or not _assignee(frappe)):
            mark(db,key,"review")
            return "review"
        from .lifecycle import apply_rating
        if enabled(frappe.conf,"ratings") and event.get("reply_to"):
            rated=apply_rating(frappe,db,event)
            if rated:
                frappe.db.commit()
                mark(db,key,"done")
                return "done"
        plan=stage(db,key,event,now)
        action=plan["action"]
        if action in {"stop","ignore"}:
            result="done"
        elif action in {"reply","task"} and has_newer_stop(db,event):
            result="review"
        elif action=="reply":
            result=_send(db,event,key,plan["body"],frappe.conf)
            if result=="done":
                acknowledge(db,key,confirmed=True)
        elif action=="task":
            # Never circumvent the existing production task guard.
            if not enabled(frappe.conf,"task_bridge"):
                result="review"
            else:
                task=create_reviewed_task(key,request_type=plan["request_type"])
                if not task.get("task"):
                    result="review"
                else:
                    # Persist Frappe task first; only then advance conversation state.
                    frappe.db.commit()
                    acknowledge(db,key,confirmed=True,task=task["task"])
                    # Confirmation is a distinct one-attempt send, not a task retry.
                    result=_send(db,event,key,"Your support task has been created: "+task["task"],frappe.conf)
        else:
            result="review"
        mark(db,key,result)
        return result
    except Exception:
        frappe.db.rollback()
        mark(db,key,"uncertain")
        # No raw customer data, credentials or exception details in returned results.
        return "uncertain"


@contextlib.contextmanager
def exclusive(private_dir):
    path=os.path.join(private_dir,"merchant-whatsapp","executor.lock")
    fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        if os.fstat(fd).st_mode & 0o077:
            raise ValueError("Unsafe runner lock")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def run_once(limit=20):
    """Bench-only execution, disabled unless explicitly approved on staging."""
    import frappe
    if frappe.session.user!="Administrator":
        raise PermissionError("Administrator required")
    if not enabled(frappe.conf,"bot_execute"):
        return {"enabled":False,"processed":0}
    if enabled(frappe.conf,"bot_review"):
        raise ValueError("Review staging and execution must not run together")
    if not all(enabled(frappe.conf,k) for k in ("ingress","chat","send","task_bridge")):
        raise ValueError("Prerequisite flags missing")
    private_dir=frappe.get_site_path("private")
    db=open_store(private_dir)
    try:
        with exclusive(private_dir):
            rows=pending(db,max(1,min(50,int(limit))))
            counts={}
            for (key,) in rows:
                result=execute_one(frappe,db,key)
                counts[result]=counts.get(result,0)+1
                # An unresolved side effect stops this batch for operator review.
                if result=="uncertain":
                    break
            return {"enabled":True,"processed":sum(counts.values()),"results":counts}
    finally:
        db.close()
