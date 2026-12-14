"""Explicit, gated bridge from a verified private inbox to existing merchant tasks.

No public RPC, no scheduler, no automatic sends. The current legacy controller
must be reviewed and adapted before WhatsApp provenance can be accepted.
"""
import hashlib
import html
import json
import re

from .inbox import open_store
from .chat_store import registered_number
from .routing import Merchant, contact_key, event_key, plan_intake

TASK = "Merchant Follow Up Task"


def record_names(key):
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
        raise ValueError("Invalid inbox event key")
    # Fixed, deterministic names prevent duplicate Issue/Communication inserts
    # if an operator retries after a MariaDB commit but before inbox bookkeeping.
    return "WA-I-" + key, "WA-C-" + key


def read_event(db, key, phone_id):
    record_names(key)
    row = db.execute("SELECT event_type,payload FROM events WHERE event_key=?", (key,)).fetchone()
    if not row or row[0] != "message":
        raise ValueError("Verified message event not found")
    event = json.loads(row[1])
    if event.get("idempotency_key") != key or event_key("WhatsApp", phone_id, event.get("source_id")) != key:
        raise ValueError("Inbox event identity mismatch")
    if not contact_key("WhatsApp", event.get("sender")):
        raise ValueError("Invalid message sender")
    return event


def task_plan(event, merchants, assignee):
    if event.get("selection") == "merchant_support":
        request_type = "Talk to Support"
    elif event.get("kind") == "text" and str(event.get("body") or "").strip():
        request_type = "Issue"
        # Explicit operator review is required for text; not every chat is an issue.
    else:
        return {"action": "manual_review", "reason": "unsupported_message"}
    return plan_intake("WhatsApp", event.get("sender"), event.get("source_id"),
                       merchants, authenticated=True, enabled=True, assignee=assignee,
                       request_type=request_type, body=event.get("body"))


def _matches(frappe, sender):
    # Read only contact fields; never fetch banking or identity data.
    rows = frappe.get_all("Master Data", fields=["name","mid_number","cell_number","business_phone_number"])
    matches = []
    for row in rows:
        for field in ("cell_number", "business_phone_number"):
            value = row.get(field)
            if registered_number(value) == sender:
                matches.append(Merchant(row["name"], row.get("mid_number"), value))
                break
    return matches


def _assignee(frappe):
    user = frappe.db.get_single_value("Merchant Support Settings", "default_assigned_to")
    if not user or not frappe.db.exists("User", {"name":user,"enabled":1,"user_type":"System User"}):
        return None
    if user != "Administrator" and not frappe.db.exists("Has Role", {
        "parent":user,"parenttype":"User","role":["in",["Ariipay","System Manager"]]}):
        return None
    return user


def _prepare(frappe, key, request_type=None):
    phone_id = frappe.conf.get("merchant_whatsapp_phone_number_id")
    if not phone_id:
        raise ValueError("Provider phone ID not configured")
    db = open_store(frappe.get_site_path("private"))
    try:
        event = read_event(db, key, phone_id)
    finally:
        db.close()
    matches = _matches(frappe, event["sender"])
    if len(matches) != 1 or event.get("merchant") != matches[0].name:
        return event, {"action":"manual_review","reason":"merchant_binding_changed"}
    assignee = _assignee(frappe)
    if request_type is None:
        plan = task_plan(event, matches, assignee)
    else:
        plan = plan_intake("WhatsApp",event["sender"],event["source_id"],matches,
                           authenticated=True,enabled=True,assignee=assignee,
                           request_type=request_type,body=event.get("body"))
    return event, plan


def preview(event_key_value):
    """Bench-only preview. Returns no message text or customer contact details."""
    import frappe
    event, plan = _prepare(frappe, event_key_value)
    return {"action":plan["action"],"reason":plan.get("reason"),
            "matched_merchant":plan["action"]=="create_task",
            "request_type":plan.get("task",{}).get("support_request_type"),
            "activated":False}


def _existing(frappe, issue, communication, plan):
    names = frappe.get_all(TASK, filters={"source_issue":issue},
                           fields=["name","source_communication","master_data","support_channel"],limit_page_length=2)
    if not names:
        return None
    if len(names) != 1 or names[0].source_communication != communication or (
        names[0].master_data != plan["task"]["master_data"] or names[0].support_channel != "WhatsApp"):
        raise ValueError("Existing task provenance mismatch")
    return names[0].name


def create_reviewed_task(event_key_value, request_type=None):
    """Bench-only, explicitly reviewed staging operation. Disabled by default."""
    import frappe
    if frappe.conf.get("merchant_whatsapp_task_bridge_enabled") != 1:
        raise ValueError("Task bridge disabled")
    if frappe.session.user != "Administrator":
        raise PermissionError("Administrator required")
    event, plan = _prepare(frappe, event_key_value, request_type)
    if plan["action"] != "create_task":
        return {"created":False,"action":plan["action"],"reason":plan.get("reason")}
    issue, communication = record_names(event_key_value)
    existing = _existing(frappe, issue, communication, plan)
    if existing:
        return {"created":False,"task":existing,"duplicate":True}
    if frappe.db.exists("Issue", issue) or frappe.db.exists("Communication", communication):
        raise ValueError("Partial or conflicting provenance; review required")
    task = dict(plan["task"])
    # Escape untrusted content before storing in rich-text fields.
    subject = task["task_name"]
    body = html.escape(task.get("description") or "").replace("\n","<br>")
    frappe.db.savepoint("merchant_wa_bridge")
    old_flag = frappe.flags.get("merchant_whatsapp_verified_event")
    try:
        frappe.get_doc({"doctype":"Issue","subject":subject,"description":body,
                        "status":"Open"}).insert(set_name=issue)
        frappe.get_doc({"doctype":"Communication","subject":subject,"content":body,
                        "communication_type":"Communication","communication_medium":"Chat",
                        "sent_or_received":"Received","phone_no":event["sender"],
                        "message_id":event["source_id"],"reference_doctype":"Issue",
                        "reference_name":issue}).insert(set_name=communication)
        # The private reviewed controller must verify this request-local flag and
        # the corresponding Issue/Communication identity. Never accept a client flag.
        frappe.flags.merchant_whatsapp_verified_event = {
            "issue":issue,"communication":communication,"merchant":task["master_data"],
            "request_type":task["support_request_type"],"event_key":event_key_value}
        doc = frappe.get_doc(dict(task,doctype=TASK,source_issue=issue,source_communication=communication))
        doc.insert()
        if (doc.support_channel != "WhatsApp" or doc.source_issue != issue or
            doc.source_communication != communication or doc.master_data != task["master_data"]):
            raise ValueError("Legacy task guard rejected WhatsApp provenance")
        return {"created":True,"task":doc.name}
    except Exception:
        frappe.db.rollback(save_point="merchant_wa_bridge")
        raise
    finally:
        frappe.flags.merchant_whatsapp_verified_event = old_flag
