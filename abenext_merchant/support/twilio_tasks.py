"""Twilio-only verified support task bridge and bounded lifecycle notices.

The existing Before Save guard must authorize each insert. Never bypass DocType
permissions, existing scripts, or task assignment validation. No raw chat text
is copied into CRM records. All side effects require explicit pilot flags.
"""
import hashlib
import time
from . import twilio_pilot as p,twilio_support as s
from .task_bridge import _assignee

TASK="Merchant Follow Up Task"
TYPES={"Customer reported an issue":"Issue","Customer callback request":"Talk to Support",
       "Customer support request":"Talk to Support"}
NOTICE={"Open":"Your support request has been created.",
        "In Progress":"Our support team is working on your request.",
        "Completed":"Your support request is complete."}


def names(c,sid):
    if not p.SM.fullmatch(sid or ""):
        raise ValueError("Invalid verified message SID")
    key=hashlib.sha256(("twilio-task\0"+p.scope(c)+"\0"+sid).encode()).hexdigest()
    return "TW-I-"+key,"TW-C-"+key


def initialize(db):
    s.initialize_queue(db)
    db.execute("""CREATE TABLE IF NOT EXISTS twilio_task_link (
        scope TEXT NOT NULL, message_id TEXT NOT NULL, merchant TEXT NOT NULL,
        recipient TEXT NOT NULL, subject TEXT NOT NULL, state TEXT NOT NULL, task TEXT,
        PRIMARY KEY(scope,message_id))""")
    db.commit()


def evidence(db,c,merchant,sid,now=None):
    now=int(time.time()) if now is None else now
    if not p.SM.fullmatch(sid or "") or not p.can_send(db,c,merchant,"whatsapp",now):
        return None
    row=db.execute("""SELECT q.subject,m.stamp FROM support_review q JOIN messages m
        ON m.scope=q.scope AND m.id=q.message_id AND m.merchant=q.merchant AND m.recipient=q.recipient
        WHERE q.scope=? AND q.message_id=? AND q.merchant=? AND q.recipient=?
        AND m.channel='whatsapp' AND m.direction='Received' AND m.state='received'""",
        (p.scope(c),sid,merchant,c["test_recipient"])).fetchone()
    if not row or row[0] not in TYPES or not 0<=now-row[1]<=300:
        return None
    # Reconstruct the immediate preceding prompt, not just an arbitrary queue entry.
    previous=db.execute("""SELECT direction,body,state FROM messages WHERE scope=? AND merchant=?
        AND recipient=? AND channel='whatsapp' AND
        (stamp<? OR (stamp=? AND rowid<(SELECT rowid FROM messages WHERE scope=? AND id=?)))
        ORDER BY stamp DESC,rowid DESC LIMIT 1""",
        (p.scope(c),merchant,c["test_recipient"],row[1],row[1],p.scope(c),sid)).fetchone()
    expected={"Customer reported an issue":s.ASK,"Customer callback request":s.CALLBACK,
              "Customer support request":s.HUMAN}[row[0]]
    if not previous or previous[0]!="Sent" or previous[1]!=expected or previous[2] not in {"accepted","queued","sent","delivered","read"}:
        return None
    return {"subject":row[0],"request_type":TYPES[row[0]]}


def claim(db,c,merchant,sid,now=None):
    initialize(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        info=evidence(db,c,merchant,sid,now)
        if not info:
            return None
        # An uncertain prior task in this test thread requires operator review.
        if db.execute("""SELECT 1 FROM twilio_task_link WHERE scope=? AND merchant=?
            AND recipient=? AND state IN ('creating','uncertain')""",
            (p.scope(c),merchant,c["test_recipient"])).fetchone():
            return None
        inserted=db.execute("""INSERT OR IGNORE INTO twilio_task_link VALUES(?,?,?,?,?,'creating',NULL)""",
            (p.scope(c),sid,merchant,c["test_recipient"],info["subject"])).rowcount
        return info if inserted else None


def finish(db,c,sid,state,task=None):
    if state not in {"created","uncertain"} or (state=="created" and not task):
        raise ValueError("Invalid task state")
    with db:
        db.execute("""UPDATE twilio_task_link SET state=?,task=? WHERE scope=? AND message_id=? AND state='creating'""",
            (state,task,p.scope(c),sid))


def enabled(frappe):
    return (all(frappe.conf.get("merchant_twilio_"+k+"_enabled") in (1,"1",True)
                for k in ("whatsapp","support_menu","bot","tasks"))
            and not any(frappe.conf.get("merchant_whatsapp_"+k+"_enabled") in (1,"1",True)
                for k in ("worker","send","bot_execute")))


def incoming_matches(frappe,c,merchant,sid,issue,communication):
    if names(c,sid)!=(issue,communication) or not frappe.db.exists("Issue",issue):
        return False
    incoming=frappe.db.get_value("Communication",communication,
        ["communication_medium","sent_or_received","reference_doctype","reference_name","phone_no","message_id"],as_dict=True)
    return bool(incoming and all(incoming.get(k)==v for k,v in (
        ("communication_medium","Chat"),("sent_or_received","Received"),
        ("reference_doctype","Issue"),("reference_name",issue),
        ("phone_no",c["test_recipient"]),("message_id",sid))))


def allowed(frappe,issue,communication,merchant,request_type,assigned_to):
    """Read-only second check called inside the existing Before Save script."""
    if frappe.session.user!="Administrator" or not frappe.flags.get("in_safe_exec") or not enabled(frappe):
        return False
    flag=frappe.flags.get("merchant_twilio_verified_event")
    if not isinstance(flag,dict) or any(flag.get(k)!=v for k,v in (
        ("issue",issue),("communication",communication),("merchant",merchant),("request_type",request_type))):
        return False
    try:
        from . import twilio_api as api
        c=api.config()
        sid=flag.get("message_id")
        if (not p.configured(c,"whatsapp") or assigned_to!=c["test_user"] or _assignee(frappe)!=assigned_to
                or api.binding(c,assigned_to,True)!=merchant or not incoming_matches(frappe,c,merchant,sid,issue,communication)
                or frappe.db.exists(TASK,{"source_issue":issue})):
            return False
        with p.store(api.private()) as db:
            initialize(db)
            info=evidence(db,c,merchant,sid)
            row=db.execute("""SELECT state,subject FROM twilio_task_link WHERE scope=? AND message_id=?
                AND merchant=? AND recipient=?""",(p.scope(c),sid,merchant,c["test_recipient"])).fetchone()
            return bool(info and info["request_type"]==request_type and row==("creating",info["subject"]))
    except Exception:
        return False


def create_task(frappe,c,merchant,sid,info):
    from . import twilio_api as api
    actor=c["test_user"]
    if (frappe.session.user!="Administrator" or not enabled(frappe)
            or _assignee(frappe)!=actor or api.binding(c,actor,True)!=merchant):
        raise ValueError("Task bridge not authorized")
    master=frappe.get_doc("Master Data",merchant)
    if not master.mid_number:
        raise ValueError("Merchant MID missing")
    issue,communication=names(c,sid)
    if frappe.db.exists("Issue",issue) or frappe.db.exists("Communication",communication) or frappe.db.exists(TASK,{"source_issue":issue}):
        raise ValueError("Existing or partial task provenance; review required")
    subject=info["subject"]
    # Store only fixed subject and verified provenance, not private chat content.
    description="Verified WhatsApp support request. Review the original conversation in the merchant communication panel."
    previous=frappe.flags.get("merchant_twilio_verified_event")
    frappe.db.savepoint("merchant_twilio_task")
    try:
        frappe.get_doc({"doctype":"Issue","subject":subject,"description":description,
                        "status":"Open"}).insert(set_name=issue)
        frappe.get_doc({"doctype":"Communication","subject":subject,"content":description,
                        "communication_type":"Communication","communication_medium":"Chat","sent_or_received":"Received",
                        "phone_no":c["test_recipient"],"message_id":sid,"reference_doctype":"Issue",
                        "reference_name":issue}).insert(set_name=communication)
        frappe.flags.merchant_twilio_verified_event={"issue":issue,"communication":communication,
                "merchant":merchant,"message_id":sid,"request_type":info["request_type"]}
        doc=frappe.get_doc({"doctype":TASK,"task_name":subject,"description":description,
            "master_data":merchant,"mid_number":master.mid_number,"assigned_to":actor,
            "status":"Open","priority":"Medium","progress":0,"recurrence":"None",
            "support_channel":"WhatsApp","support_request_type":info["request_type"],
            "source_issue":issue,"source_communication":communication})
        doc.insert()
        if (doc.support_channel,doc.master_data,doc.source_issue,doc.source_communication,doc.assigned_to)!=(
            "WhatsApp",merchant,issue,communication,actor):
            raise ValueError("Existing task validation rejected provenance")
        frappe.db.commit()
        return doc.name
    except Exception:
        frappe.db.rollback(save_point="merchant_twilio_task")
        raise
    finally:
        frappe.flags.merchant_twilio_verified_event=previous


def notices(db,c,merchant,actor,task_lookup,transport,allowed_now,now=None):
    """At most one verified status notice per tick, single-attempt outbox."""
    now=int(time.time()) if now is None else now
    if not allowed_now():
        return "disabled"
    initialize(db)
    links=db.execute("""SELECT message_id,task FROM twilio_task_link WHERE scope=? AND merchant=? AND recipient=?
        AND state='created' ORDER BY rowid DESC LIMIT 20""",
        (p.scope(c),merchant,c["test_recipient"])).fetchall()
    for sid,task in links:
        current=task_lookup(task,sid)
        if current not in NOTICE:
            continue
        request=hashlib.sha256(("twilio-task-notice\0"+p.scope(c)+"\0"+sid+"\0"+current).encode()).hexdigest()[:32]
        body=NOTICE[current]
        new,state=p.claim_message(db,c,merchant,actor,"whatsapp",body,request,now)
        if not new:
            if state in {"held","sending","uncertain","blocked"}:
                return state
            continue
        if not allowed_now() or not p.can_send(db,c,merchant,"whatsapp",now):
            p.finish_message(db,c,request,"rejected")
            return "blocked"
        try:
            state,provider=transport(c,"whatsapp",body)
            p.finish_message(db,c,request,state,provider)
        except Exception:
            p.finish_message(db,c,request,"uncertain")
            return "uncertain"
        return state
    return "idle"


def tick():
    import frappe
    from . import twilio_api as api
    if frappe.session.user!="Administrator" or not enabled(frappe):
        return {"status":"disabled"}
    c=api.config()
    actor=c.get("test_user")
    if not p.configured(c,"whatsapp") or _assignee(frappe)!=actor:
        return {"status":"assignee_or_config_missing"}
    merchant=api.binding(c,actor,True)
    if not merchant:
        return {"status":"unmatched"}
    with p.store(api.private()) as db:
        initialize(db)
        rows=db.execute("""SELECT message_id FROM support_review WHERE scope=? AND merchant=?
          AND recipient=? ORDER BY stamp DESC LIMIT 20""",(p.scope(c),merchant,c["test_recipient"])).fetchall()
        for (sid,) in rows:
            info=claim(db,c,merchant,sid)
            if not info:
                continue
            try:
                task=create_task(frappe,c,merchant,sid,info)
                finish(db,c,sid,"created",task)
                return {"status":"created"}
            except Exception:
                finish(db,c,sid,"uncertain")
                return {"status":"uncertain"}
        if not api.enabled("notifications"):
            return {"status":"idle"}
        def allowed_now():
            return enabled(frappe) and api.enabled("notifications") and api.config()==c and api.binding(c,actor,True)==merchant and _assignee(frappe)==actor
        def lookup(task,sid):
            row=frappe.db.get_value(TASK,task,["status","master_data","support_channel","source_issue","source_communication","assigned_to"],as_dict=True)
            if not row or row.get("master_data")!=merchant or row.get("support_channel")!="WhatsApp" or row.get("assigned_to")!=actor:
                return None
            if not incoming_matches(frappe,c,merchant,sid,row.get("source_issue"),row.get("source_communication")):
                return None
            return row.get("status")
        return {"status":notices(db,c,merchant,actor,lookup,api.transport,allowed_now)}


def task_links(db,c,merchant):
    initialize(db)
    rows=db.execute("""SELECT subject,state,task FROM twilio_task_link WHERE scope=? AND merchant=?
        AND recipient=? ORDER BY rowid DESC LIMIT 20""",(p.scope(c),merchant,c["test_recipient"])).fetchall()
    # Expose status only; the task ID is not needed for the automatic mode.
    return [{"subject":row[0],"state":row[1]} for row in rows]
