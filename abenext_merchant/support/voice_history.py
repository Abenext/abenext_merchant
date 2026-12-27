"""Internal call history primitives; migration and signed callback wiring required."""
import re
import frappe

DOCTYPE = "AriPay Voice Call"

def schema():
    return [
        {"fieldname":"call_sid","label":"Call SID","fieldtype":"Data","reqd":1,"unique":1},
        {"fieldname":"agent","label":"Agent","fieldtype":"Link","options":"User"},
        {"fieldname":"master_data","label":"Master Data","fieldtype":"Link","options":"Master Data"},
        {"fieldname":"direction","label":"Direction","fieldtype":"Select","options":"Incoming\nOutgoing"},
        {"fieldname":"customer_number","label":"Customer Number","fieldtype":"Data"},
        {"fieldname":"business_number","label":"Business Number","fieldtype":"Data"},
        {"fieldname":"call_status","label":"Call Status","fieldtype":"Data"},
        {"fieldname":"started_at","label":"Started At","fieldtype":"Datetime"},
        {"fieldname":"duration_seconds","label":"Duration (Seconds)","fieldtype":"Int"},
        {"fieldname":"recording_sid","label":"Recording SID","fieldtype":"Data"},
        {"fieldname":"recording_consent","label":"Recording Consent","fieldtype":"Check"},
        {"fieldname":"recording_status","label":"Recording Status","fieldtype":"Data"},
    ]

def install_schema():
    """Explicit administrator migration; never invoked from a guest callback."""
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required", frappe.PermissionError)
    if frappe.db.exists("DocType", DOCTYPE):
        return
    frappe.get_doc({"doctype":"DocType","name":DOCTYPE,"module":"Abenext Merchant",
        "custom":1,"autoname":"field:call_sid","fields":schema(),
        "permissions":[{"role":"System Manager","read":1,"report":1}]}).insert()

@frappe.whitelist()
def my_history(limit=50):
    user = frappe.session.user
    if user == "Guest":
        frappe.throw("Login required", frappe.PermissionError)
    from abenext_merchant.support.voice_access import agent_access
    agent_access()
    rows = frappe.get_all(DOCTYPE, filters={"agent":user}, fields=[
        "call_sid","master_data","direction","customer_number","business_number",
        "call_status","started_at","duration_seconds","recording_status"],
        order_by="started_at desc", limit_page_length=max(1,min(int(limit),100)))
    return [row for row in rows if not row.master_data or frappe.has_permission("Master Data", "read", doc=row.master_data)]

def attach_recording(call_sid, recording_sid, status):
    """Internal only: invoke after validating provider signature and call ownership."""
    if not re.fullmatch(r"CA[0-9a-fA-F]{32}",call_sid or "") or not re.fullmatch(r"RE[0-9a-fA-F]{32}",recording_sid or ""):
        raise ValueError("Invalid provider identifier")
    if status not in ("completed","absent","failed","in-progress"):
        raise ValueError("Invalid recording status")
    doc = frappe.get_doc(DOCTYPE,call_sid)
    if not doc.recording_consent:
        raise ValueError("Recording consent missing")
    if doc.recording_sid and doc.recording_sid != recording_sid:
        raise ValueError("Recording mismatch")
    if doc.recording_status == "completed":
        return
    doc.recording_sid = recording_sid
    doc.recording_status = status
    doc.save(ignore_permissions=True)
