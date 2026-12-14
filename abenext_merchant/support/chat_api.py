"""Authenticated Master Data chat endpoints. All live functionality is opt-in."""
import re
import time

import frappe
import requests

from .chat_store import (registered_number, matching_merchants, window_open,
                         claim_send, finish_send, history, opted_out)
from .inbox import open_store


def _enabled(key):
    return frappe.conf.get(key) in (1, "1", True)


def _context(merchant, recipient, write=False):
    if frappe.session.user == "Guest" or not (
        frappe.session.user == "Administrator" or
        set(frappe.get_roles()) & {"Ariipay", "System Manager"}
    ):
        frappe.throw("Not permitted", frappe.PermissionError)
    doc = frappe.get_doc("Master Data", merchant)
    doc.check_permission("read")
    if write:
        doc.check_permission("write")
    number = registered_number(recipient)
    if not number or number not in {
        registered_number(doc.cell_number), registered_number(doc.business_phone_number)
    }:
        frappe.throw("Invalid registered recipient")
    rows = frappe.get_all("Master Data", fields=["name","cell_number","business_phone_number"])
    if matching_merchants(rows, number) != {doc.name}:
        frappe.throw("Recipient requires merchant verification")
    phone_id = str(frappe.conf.get("merchant_whatsapp_phone_number_id") or "")
    if not re.fullmatch(r"[0-9]{1,32}", phone_id):
        frappe.throw("WhatsApp provider is not configured")
    return doc.name, number, phone_id


@frappe.whitelist(methods=["GET","POST"])
def get_history(merchant, recipient, limit=50):
    if not _enabled("merchant_whatsapp_chat_enabled"):
        return {"enabled":False,"messages":[],"can_send":False}
    merchant, recipient, phone_id = _context(merchant, recipient)
    db = open_store(frappe.get_site_path("private"))
    try:
        from .incoming_calls import ringing
        incoming=None
        if all(_enabled("merchant_whatsapp_"+k+"_enabled") for k in
                    ("calling_check","call_signaling","call_browser","call_incoming","ingress","worker")) and recipient==registered_number(frappe.conf.get("merchant_whatsapp_call_test_recipient")) and not opted_out(db,merchant,phone_id,recipient):
            incoming=ringing(db,merchant,phone_id,recipient)
        return {"incoming_call":incoming,"enabled":True,"messages":history(db,merchant,phone_id,recipient,limit),
                "can_send":_enabled("merchant_whatsapp_send_enabled") and
                           window_open(db,merchant,phone_id,recipient) and not opted_out(db,merchant,phone_id,recipient),
                "media_enabled":_enabled("merchant_whatsapp_media_enabled"),
                "recording_enabled":_enabled("merchant_whatsapp_media_enabled") and _enabled("merchant_whatsapp_recording_enabled"),
                "calling_check_enabled":_enabled("merchant_whatsapp_calling_check_enabled"),
                "test_call_enabled":all(_enabled("merchant_whatsapp_"+k+"_enabled") for k in
                    ("calling_check","call_signaling","call_browser","call_incoming","ingress","worker")) and
                    recipient==registered_number(frappe.conf.get("merchant_whatsapp_call_test_recipient")) and
                    not opted_out(db,merchant,phone_id,recipient)}
    finally:
        db.close()


def _transport(phone_id, version, token, recipient, body):
    """No automatic retries or redirects. Uncertain outcomes require reconciliation."""
    try:
        response = requests.post(
            f"https://graph.facebook.com/{version}/{phone_id}/messages",
            headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"},
            json={"messaging_product":"whatsapp","recipient_type":"individual","to":recipient,
                  "type":"text","text":{"body":body}},
            timeout=(5,20),allow_redirects=False)
        if response.status_code in (400,401,403,404,422):
            return "rejected",None
        if not 200 <= response.status_code < 300:
            return "uncertain",None
        data=response.json()
        provider_id=data["messages"][0]["id"]
        if not isinstance(provider_id,str) or not provider_id or len(provider_id)>512:
            return "uncertain",None
        return "accepted",provider_id
    except (requests.RequestException, ValueError, TypeError, KeyError, IndexError):
        return "uncertain",None


@frappe.whitelist(methods=["POST"])
def send_text(merchant, recipient, body, request_id):
    if not _enabled("merchant_whatsapp_chat_enabled") or not _enabled("merchant_whatsapp_send_enabled"):
        frappe.throw("WhatsApp sending is disabled")
    merchant, recipient, phone_id = _context(merchant,recipient,write=True)
    version=str(frappe.conf.get("merchant_whatsapp_graph_version") or "")
    token=frappe.conf.get("merchant_whatsapp_access_token")
    if not re.fullmatch(r"v[0-9]{1,3}\.[0-9]{1,2}",version) or not isinstance(token,str) or not token:
        frappe.throw("WhatsApp provider is not configured")
    db=open_store(frappe.get_site_path("private"))
    try:
        now=int(time.time())
        if opted_out(db,merchant,phone_id,recipient):
            frappe.throw("Customer has opted out of WhatsApp messages")
        if not window_open(db,merchant,phone_id,recipient,now):
            frappe.throw("Customer service window closed; approved template required")
        new,state=claim_send(db,request_id,merchant,phone_id,recipient,frappe.session.user,body,now)
        if not new:
            return {"status":state,"duplicate":True}
        state,provider_id=_transport(phone_id,version,token,recipient,body)
        finish_send(db,request_id,state,provider_id)
        return {"status":state,"duplicate":False}
    finally:
        db.close()
