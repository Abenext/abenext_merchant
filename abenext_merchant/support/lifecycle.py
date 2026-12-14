"""Task status notices and verified rating persistence on existing CRM records."""
import json
import re
import time
from .routing import event_key
from .task_bridge import read_event, record_names, _matches
from .chat_store import initialize_outbox, opted_out, window_open
from .inbox import open_store

TASK="Merchant Follow Up Task"


def initialize(db):
    initialize_outbox(db)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS task_notices (
          request_id TEXT PRIMARY KEY, task TEXT NOT NULL, origin TEXT NOT NULL,
          kind TEXT NOT NULL, created INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS worker_cursor (
          name TEXT PRIMARY KEY,value TEXT NOT NULL
        )""")


def origin_for(frappe,db,task):
    issue=task.get("source_issue") or ""
    if task.get("support_channel")!="WhatsApp" or not re.fullmatch(r"WA-I-[0-9a-f]{64}",issue):
        return None
    key=issue[5:]
    if record_names(key)!=(issue,task.get("source_communication")):
        return None
    try:
        event=read_event(db,key,frappe.conf.get("merchant_whatsapp_phone_number_id"))
    except (ValueError,TypeError):
        return None
    matches=_matches(frappe,event["sender"])
    if len(matches)!=1 or matches[0].name!=task.get("master_data") or event.get("merchant")!=matches[0].name:
        return None
    incoming=frappe.db.get_value("Communication",task["source_communication"],
        ["communication_medium","sent_or_received","reference_doctype","reference_name","phone_no","message_id"],as_dict=True)
    if not incoming or any(incoming.get(k)!=v for k,v in (
        ("communication_medium","Chat"),("sent_or_received","Received"),("reference_doctype","Issue"),
        ("reference_name",issue),("phone_no",event["sender"]),("message_id",event["source_id"]))):
        return None
    return event


def notice_kind(status):
    return {"In Progress":"work_started","Completed":"completed_rating"}.get(status)


def reserve_notice(db,task,origin,kind,now):
    initialize(db)
    key=event_key("task-notice",task,kind)
    request=event_key("bot",key)[:32]
    with db:
        db.execute("INSERT INTO task_notices VALUES(?,?,?,?,?) ON CONFLICT(request_id) DO NOTHING",
                   (request,task,origin,kind,now))
    return key,request


def rating_target(db,event):
    """Require an exact reply to a provider-accepted completion message."""
    initialize(db)
    if event.get("kind")!="text" or str(event.get("body") or "").strip() not in {"1","2","3","4","5"}:
        return None
    ref=event.get("reply_to")
    if not isinstance(ref,str) or not ref:
        return None
    rows=db.execute("""SELECT n.task,n.origin,o.created FROM task_notices n
      JOIN outbound o ON o.request_id=n.request_id
      WHERE n.kind='completed_rating' AND o.state='accepted' AND o.provider_id=?
      AND o.merchant=? AND o.phone_id=? AND o.recipient=? LIMIT 2""",
      (ref,event.get("merchant"),event.get("phone_id"),event.get("sender"))).fetchall()
    if len(rows)!=1:
        return None
    task,origin,created=rows[0]
    ts=event.get("timestamp")
    if not isinstance(ts,int) or not created<=ts<=created+7*86400:
        return None
    return task,origin,int(str(event["body"]).strip())


def rating_allowed(frappe,task,communication,rating):
    if frappe.session.user!="Administrator" or not frappe.flags.get("in_safe_exec"):
        return False
    if frappe.conf.get("merchant_whatsapp_ratings_enabled") not in (1,"1",True):
        return False
    flag=frappe.flags.get("merchant_whatsapp_verified_rating")
    if not isinstance(flag,dict):
        return False
    try:
        rating=int(rating)
        key=flag["event_key"]
        if not re.fullmatch(r"[0-9a-f]{64}",key) or communication!="WA-R-"+key:
            return False
        if (flag["task"],flag["communication"],flag["rating"])!=(task,communication,rating):
            return False
        db=open_store(frappe.get_site_path("private"))
        try:
            event=read_event(db,key,frappe.conf.get("merchant_whatsapp_phone_number_id"))
            target=rating_target(db,event)
            current=frappe.db.get_value(TASK,task,
              ["name","master_data","support_channel","source_issue","source_communication","status","feedback_rating"],as_dict=True)
            if not current or current["status"]!="Completed" or current.get("feedback_rating"):
                return False
            origin=origin_for(frappe,db,current)
            if not target or not origin or target!=(task,origin["idempotency_key"],rating):
                return False
            if event["merchant"]!=origin["merchant"] or event["sender"]!=origin["sender"]:
                return False
            incoming=frappe.db.get_value("Communication",communication,
              ["reference_doctype","reference_name","communication_medium","sent_or_received","phone_no","message_id"],as_dict=True)
            return bool(incoming and all(incoming.get(k)==v for k,v in (
                ("reference_doctype",TASK),("reference_name",task),("communication_medium","Chat"),
                ("sent_or_received","Received"),("phone_no",event["sender"]),("message_id",event["source_id"]))))
        finally:
            db.close()
    except (ValueError,KeyError,TypeError,OSError):
        return False


def apply_rating(frappe,db,event):
    target=rating_target(db,event)
    if not target:
        return False
    task,origin_key,rating=target
    # Lock row before read/modify; all writes go through existing save validation.
    if not frappe.db.get_value(TASK,task,"name",for_update=True):
        return False
    doc=frappe.get_doc(TASK,task)
    origin=origin_for(frappe,db,doc.as_dict())
    if not origin or origin["idempotency_key"]!=origin_key or doc.status!="Completed" or doc.feedback_rating:
        return False
    if event.get("merchant")!=origin["merchant"] or event.get("sender")!=origin["sender"]:
        return False
    key=event["idempotency_key"]
    communication="WA-R-"+key
    if frappe.db.exists("Communication",communication):
        raise ValueError("Rating provenance already exists")
    frappe.db.savepoint("merchant_wa_rating")
    previous=frappe.flags.get("merchant_whatsapp_verified_rating")
    try:
        frappe.get_doc({"doctype":"Communication","subject":"WhatsApp customer rating",
          "content":str(rating),"communication_type":"Communication","communication_medium":"Chat",
          "sent_or_received":"Received","phone_no":event["sender"],"message_id":event["source_id"],
          "reference_doctype":TASK,"reference_name":task}).insert(set_name=communication)
        frappe.flags.merchant_whatsapp_verified_rating={"task":task,"communication":communication,
            "rating":rating,"event_key":key}
        doc.feedback_rating=rating
        doc.feedback_source="WhatsApp"
        doc.rating_communication=communication
        doc.save()
        if doc.feedback_rating!=rating or doc.feedback_source!="WhatsApp" or doc.rating_communication!=communication:
            raise ValueError("Existing task validation rejected rating")
        return True
    except Exception:
        frappe.db.rollback(save_point="merchant_wa_rating")
        raise
    finally:
        frappe.flags.merchant_whatsapp_verified_rating=previous


def run_notices(frappe,db,limit=50):
    from .executor import enabled,_send
    if not enabled(frappe.conf,"notifications") or not enabled(frappe.conf,"send"):
        return {"enabled":False,"processed":0}
    initialize(db)
    cursor=db.execute("SELECT value FROM worker_cursor WHERE name='notices'").fetchone()
    rows=frappe.get_all(TASK,filters={"support_channel":"WhatsApp","status":["in",["In Progress","Completed"]],
      "name":[">",cursor[0] if cursor else ""]},fields=["name","status","master_data","support_channel",
      "source_issue","source_communication","feedback_rating"],order_by="name asc",limit_page_length=limit)
    count=0
    for task in rows:
        origin=origin_for(frappe,db,task)
        kind=notice_kind(task["status"])
        now=int(time.time())
        if origin and kind and isinstance(origin.get("timestamp"),int) and 0<=now-origin["timestamp"]<86400:
            if not opted_out(db,origin["merchant"],origin["phone_id"],origin["sender"]) and window_open(
                db,origin["merchant"],origin["phone_id"],origin["sender"],now):
                if kind!="completed_rating" or not task.get("feedback_rating"):
                    key,request=reserve_notice(db,task["name"],origin["idempotency_key"],kind,now)
                    exists=db.execute("SELECT 1 FROM outbound WHERE request_id=?",(request,)).fetchone()
                    if not exists:
                        body=("Task "+task["name"]+": Our support team is working on your request."
                            if kind=="work_started" else "Task "+task["name"]+": Your request is complete. Reply to this message with a rating from 1 to 5.")
                        result=_send(db,origin,key,body,frappe.conf)
                        count+=1
                        if result=="uncertain":
                            return {"enabled":True,"processed":count,"held":True}
        with db:
            db.execute("INSERT INTO worker_cursor VALUES('notices',?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",(task["name"],))
    if len(rows)<limit:
        with db:
            db.execute("DELETE FROM worker_cursor WHERE name='notices'")
    return {"enabled":True,"processed":count}
