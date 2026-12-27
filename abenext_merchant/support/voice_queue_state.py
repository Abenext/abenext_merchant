"""Durable queue state; dispatch requires signed callbacks and serialized worker."""
import frappe
from abenext_merchant.support.voice_conference import sid
from abenext_merchant.support.voice_crm import normalize_number
from abenext_merchant.support.voice_numbers import verified_numbers
from abenext_merchant.support.voice_settings import operational_settings

DOCTYPE = "Abenext Voice Queue"

def install_schema():
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required",frappe.PermissionError)
    if frappe.db.exists("DocType",DOCTYPE):
        return
    fields = [
        {"fieldname":"root_call_sid","label":"Root Call SID","fieldtype":"Data","unique":1,"reqd":1},
        {"fieldname":"business_number","label":"Business Number","fieldtype":"Data","reqd":1},
        {"fieldname":"queued_at","label":"Queued At","fieldtype":"Datetime","reqd":1},
        {"fieldname":"expires_at","label":"Expires At","fieldtype":"Datetime","reqd":1},
        {"fieldname":"status","label":"Status","fieldtype":"Select","options":"Waiting\nInviting\nConnected\nCompleted\nExpired\nCancelled","reqd":1},
        {"fieldname":"assigned_agent","label":"Assigned Agent","fieldtype":"Link","options":"User"},
        {"fieldname":"conference_sid","label":"Conference SID","fieldtype":"Data"},
        {"fieldname":"invited_call_sid","label":"Invited Call SID","fieldtype":"Data","unique":1},
        {"fieldname":"voicemail_consent","label":"Voicemail Consent","fieldtype":"Check"},
        {"fieldname":"voicemail_recording_sid","label":"Voicemail Recording SID","fieldtype":"Data"},
        {"fieldname":"voicemail_status","label":"Voicemail Status","fieldtype":"Select","options":"New\nListened\nResolved","default":"New"},
    ]
    frappe.get_doc({"doctype":"DocType","name":DOCTYPE,"module":"Abenext Merchant","custom":1,"autoname":"field:root_call_sid","fields":fields,"permissions":[{"role":"System Manager","read":1,"report":1}]}).insert()

def enqueue(provider,cfg,root_call_sid,business_number):
    root = sid(root_call_sid,"CA")
    if normalize_number(business_number)!=business_number or business_number not in verified_numbers(provider,cfg):
        raise ValueError("Invalid business number")
    existing = frappe.db.get_value(DOCTYPE,root,["name","business_number"],as_dict=True)
    if existing:
        if existing.business_number!=business_number:
            raise ValueError("Queue identity mismatch")
        return existing.name
    now = frappe.utils.now_datetime()
    expires = frappe.utils.add_to_date(now,seconds=operational_settings()["queue_wait_seconds"],as_datetime=True)
    return frappe.get_doc({"doctype":DOCTYPE,"root_call_sid":root,"business_number":business_number,
        "queued_at":now,"expires_at":expires,"status":"Waiting"}).insert(ignore_permissions=True).name
