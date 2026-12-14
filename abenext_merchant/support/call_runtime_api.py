"""Explicit staff-only outbound signaling for a configured test recipient.

This is not a browser media engine. Do not enable until a supervised WebRTC
client, provider account and termination/reconciliation procedure are tested.
"""
import re

import frappe
import requests

from .calling import permission_status
from .chat_api import _enabled,_context
from .chat_store import registered_number,opted_out
from .media_api import _credentials
from .inbox import open_store
from .call_signals import claim,call_id,result,view


def _test_context(merchant,recipient):
    if not all(_enabled("merchant_whatsapp_"+key+"_enabled") for key in
               ("chat","calling_check","call_signaling","ingress")):
        frappe.throw("Test calling disabled")
    merchant,recipient,phone=_context(merchant,recipient,write=True)
    test=registered_number(frappe.conf.get("merchant_whatsapp_call_test_recipient"))
    if not test or test!=recipient:
        frappe.throw("Only the configured test recipient may be called")
    return merchant,recipient,phone


def _request(phone,body):
    version,headers=_credentials()
    try:
        response=requests.post(f"https://graph.facebook.com/{version}/{phone}/calls",
          headers=headers,json=body,timeout=(5,20),allow_redirects=False)
        if response.status_code in (400,401,403,404,422):
            return "rejected",None
        if not 200<=response.status_code<300:
            return "uncertain",None
        return "accepted",response.json()
    except (requests.RequestException,ValueError,TypeError):
        return "uncertain",None


@frappe.whitelist(methods=["POST"])
def start(merchant,recipient,request_id,sdp_offer):
    merchant,recipient,phone=_test_context(merchant,recipient)
    # Provider permission checked on every new attempt; no permission request is sent.
    if not permission_status(merchant,recipient).get("provider_allows_call"):
        frappe.throw("Customer has not granted an available call permission")
    db=open_store(frappe.get_site_path("private"))
    try:
        if opted_out(db,merchant,phone,recipient):
            frappe.throw("Customer opted out")
        new,state=claim(db,request_id,merchant,phone,recipient,frappe.session.user,sdp_offer)
        if not new:
            return {"state":state,"duplicate":True}
        state,data=_request(phone,{"messaging_product":"whatsapp","to":recipient,
          "action":"connect","session":{"sdp_type":"offer","sdp":sdp_offer},
          "biz_opaque_callback_data":request_id})
        provider=None
        if state=="accepted":
            try:
                provider=data["calls"][0]["id"]
            except (TypeError,KeyError,IndexError):
                pass
            state="requested" if call_id(provider) else "uncertain"
            if state=="uncertain":
                provider=None
        result(db,request_id,state,provider)
        return {"state":state,"duplicate":False}
    finally:
        db.close()


def _owned(db,request_id):
    if not isinstance(request_id,str) or not re.fullmatch(r"[0-9a-f]{32}",request_id):
        frappe.throw("Invalid call request")
    data=view(db,request_id,frappe.session.user)
    if not data or frappe.session.user=="Guest":
        frappe.throw("Call unavailable",frappe.PermissionError)
    return data


@frappe.whitelist(methods=["POST"])
def poll(request_id):
    db=open_store(frappe.get_site_path("private"))
    try:
        data=_owned(db,request_id)
        _context(data["merchant"],data["recipient"],write=True)
        return {"state":data["state"],"sdp_answer":data["answer"]}
    finally:
        db.close()


@frappe.whitelist(methods=["POST"])
def end(request_id):
    """Termination remains possible after feature gates are switched off."""
    db=open_store(frappe.get_site_path("private"))
    try:
        data=_owned(db,request_id)
        if data["state"] in ("ended","rejected"):
            return {"state":data["state"]}
        if not call_id(data["provider_id"]):
            return {"state":"uncertain","manual_reconciliation_required":True}
        # The session owner can hang up even if Master Data changes in the meantime.
        # Never terminate a call under a different configured business phone identity.
        if str(frappe.conf.get("merchant_whatsapp_phone_number_id"))!=data["phone_id"]:
            return {"state":"uncertain","manual_reconciliation_required":True}
        with db:
            updated=db.execute("""UPDATE test_calls SET state='ending' WHERE request_id=?
                       AND state IN ('requested','uncertain')""",(request_id,)).rowcount
        if not updated:
            return {"state":"uncertain","manual_reconciliation_required":True}
        state,body=_request(data["phone_id"],{"messaging_product":"whatsapp",
                    "call_id":data["provider_id"],"action":"terminate"})
        state="ended" if state=="accepted" and isinstance(body,dict) and body.get("success") is True else "uncertain"
        result(db,request_id,state)
        if state=="ended":
            with db:
                db.execute("UPDATE call_signals SET answer=NULL WHERE phone_id=? AND provider_id=?",(data["phone_id"],data["provider_id"]))
        return {"state":state,"manual_reconciliation_required":state!="ended"}
    finally:
        db.close()
