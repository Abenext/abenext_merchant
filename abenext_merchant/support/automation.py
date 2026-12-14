"""Durable customer conversation plans and explicit review queue.

No network or Frappe writes occur here. The worker may stage plans before the
existing private task controller is adapted. Never treat a plan as a sent reply.
"""
import json
import time
from .routing import event_key

TTL = 1800
MENU_TEXT = "Welcome to AriPay Support. Reply 1 to report an issue, 2 to talk to support, or STOP to stop automated replies."


def decide(event, state, now):
    text = str(event.get("body") or "").strip()
    lower = text.lower()
    selection = event.get("selection")
    if not event.get("merchant") or not event.get("phone_id") or not event.get("sender"):
        return {"action":"review","reason":"unmatched_merchant"}
    ts = event.get("timestamp")
    if not isinstance(ts,int) or not 0 <= now-ts < 86400:
        return {"action":"review","reason":"stale_message"}
    if lower == "stop":
        return {"action":"stop","next_state":"opted_out"}
    if state.get("mode") == "opted_out":
        if lower == "start":
            return {"action":"reply","body":MENU_TEXT,"next_state":"menu","reopt_in":True}
        return {"action":"ignore","next_state":"opted_out"}
    mode = state.get("mode") if now-state.get("updated",0) <= TTL else None
    if lower in {"hi","hello","hey","menu","start"}:
        return {"action":"reply","body":MENU_TEXT,"next_state":"menu"}
    if selection == "merchant_issue" or (mode=="menu" and lower=="1"):
        return {"action":"reply","body":"Please describe your issue.","next_state":"awaiting_issue"}
    if selection == "merchant_support" or (mode=="menu" and lower=="2"):
        return {"action":"task","request_type":"Talk to Support","next_state":"human"}
    if mode=="awaiting_issue" and event.get("kind")=="text" and text:
        return {"action":"task","request_type":"Issue","next_state":"human"}
    if mode=="awaiting_rating" and lower in {"1","2","3","4","5"} and state.get("task"):
        # Rating must be tied to the exact verified outbound request, not just phone.
        if event.get("reply_to") and event["reply_to"]==state.get("rating_message"):
            return {"action":"rating","rating":int(lower),"task":state["task"],"next_state":"human"}
    return {"action":"review","reason":"human_handover"}


def initialize(db):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS support_threads (
          thread TEXT PRIMARY KEY, state TEXT NOT NULL, updated INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS support_plans (
          event_key TEXT PRIMARY KEY, thread TEXT NOT NULL, plan TEXT NOT NULL,
          state TEXT NOT NULL DEFAULT 'review', created INTEGER NOT NULL
        )""")


def stage(db, key, event, now=None):
    now = int(time.time()) if now is None else now
    initialize(db)
    thread = event_key(event.get("merchant"),event.get("phone_id"),event.get("sender"))
    # The state change and plan are one SQLite transaction, serialized across workers.
    db.execute("BEGIN IMMEDIATE")
    try:
        prior=db.execute("SELECT plan FROM support_plans WHERE event_key=?",(key,)).fetchone()
        if prior:
            db.commit()
            return json.loads(prior[0])
        row=db.execute("SELECT state,updated FROM support_threads WHERE thread=?",(thread,)).fetchone()
        state=json.loads(row[0]) if row else {}
        state["updated"]=row[1] if row else 0
        plan=decide(event,state,now)
        db.execute("INSERT INTO support_plans(event_key,thread,plan,created) VALUES(?,?,?,?)",
                   (key,thread,json.dumps(plan),now))
        # Do not advance reply/task-dependent state until execution has succeeded.
        if plan["action"]=="stop":
            db.execute("INSERT INTO support_threads VALUES(?,?,?) ON CONFLICT(thread) DO UPDATE SET state=excluded.state,updated=excluded.updated",
                       (thread,json.dumps({"mode":"opted_out"}),now))
        db.commit()
        return plan
    except Exception:
        db.rollback()
        raise


def acknowledge(db, key, *, confirmed=False, task=None, now=None):
    """Call only after a verified successful action; no automatic retries."""
    if not confirmed:
        raise ValueError("Confirmed action required")
    now=int(time.time()) if now is None else now
    initialize(db)
    db.execute("BEGIN IMMEDIATE")
    try:
        row=db.execute("SELECT thread,plan,state FROM support_plans WHERE event_key=?",(key,)).fetchone()
        if not row:
            raise ValueError("Plan not found")
        if row[2]=="done":
            db.commit()
            return False
        plan=json.loads(row[1])
        if plan["action"] not in {"reply","task","rating"}:
            raise ValueError("Not executable")
        if plan["action"]=="task" and not task:
            raise ValueError("Existing task reference required")
        old=db.execute("SELECT state FROM support_threads WHERE thread=?",(row[0],)).fetchone()
        # Never undo a more recent opt-out with a delayed acknowledgement.
        if not old or json.loads(old[0]).get("mode")!="opted_out" or plan.get("reopt_in") is True:
            state={"mode":plan["next_state"]}
            if task:
                state["task"]=task
            db.execute("INSERT INTO support_threads VALUES(?,?,?) ON CONFLICT(thread) DO UPDATE SET state=excluded.state,updated=excluded.updated",
                       (row[0],json.dumps(state),now))
        db.execute("UPDATE support_plans SET state='done' WHERE event_key=?",(key,))
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise


def stage_pending(limit=100):
    """Bench-only staging. No sends, task inserts, scheduler or production activation."""
    import frappe
    from .inbox import open_store
    if frappe.session.user!="Administrator":
        raise PermissionError("Administrator required")
    if frappe.conf.get("merchant_whatsapp_bot_review_enabled") not in (1,"1",True):
        return {"enabled":False,"staged":0}
    db=open_store(frappe.get_site_path("private"))
    try:
        initialize(db)
        rows=db.execute("""SELECT e.event_key,e.payload FROM events e
          LEFT JOIN support_plans p ON e.event_key=p.event_key
          WHERE e.event_type='message' AND p.event_key IS NULL ORDER BY e.rowid LIMIT ?""",
          (max(1,min(100,int(limit))),)).fetchall()
        counts={}
        for key,payload in rows:
            action=stage(db,key,json.loads(payload))["action"]
            counts[action]=counts.get(action,0)+1
        return {"enabled":True,"staged":len(rows),"actions":counts}
    finally:
        db.close()
