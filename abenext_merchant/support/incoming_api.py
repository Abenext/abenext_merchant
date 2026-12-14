"""Incoming test call RPCs. Explicit staff actions only."""
import hashlib
import frappe
from .call_runtime_api import _test_context,_request,_owned
from .chat_api import _enabled
from .chat_store import opted_out
from .inbox import open_store
from .call_signals import result,renew_lease,audio_sdp
from .incoming_calls import get_offer,reserve,transition,reserve_reject,initialize


def context(merchant,recipient):
    if not _enabled("merchant_whatsapp_call_incoming_enabled"):
        frappe.throw("Incoming test calling disabled")
    return _test_context(merchant,recipient)


def ok(state,data):
    return state=="accepted" and isinstance(data,dict) and data.get("success") is True


def _db():
    return open_store(frappe.get_site_path("private"))


@frappe.whitelist(methods=["POST"])
def offer(merchant,recipient,incoming_id):
    merchant,recipient,phone=context(merchant,recipient)
    db=_db()
    try:
        if opted_out(db,merchant,phone,recipient):
            frappe.throw("Call unavailable")
        sdp=get_offer(db,incoming_id,merchant,phone,recipient)
        if not sdp:
            frappe.throw("Call no longer available")
        return {"sdp_offer":sdp}
    finally:
        db.close()


@frappe.whitelist(methods=["POST"])
def pre_accept(merchant,recipient,incoming_id,request_id,sdp_answer):
    merchant,recipient,phone=context(merchant,recipient)
    db=_db()
    try:
        if opted_out(db,merchant,phone,recipient):
            frappe.throw("Call unavailable")
        provider=reserve(db,incoming_id,merchant,phone,recipient,frappe.session.user,request_id,sdp_answer)
        try:
            state,data=_request(phone,{"messaging_product":"whatsapp","call_id":provider,"action":"pre_accept",
                         "session":{"sdp_type":"answer","sdp":sdp_answer}})
        except Exception:
            state,data="uncertain",None
        if ok(state,data) and transition(db,incoming_id,"pre_accepting","pre_accepted"):
            result(db,request_id,"requested",provider)
            renew_lease(db,request_id,frappe.session.user)
            return {"state":"pre_accepted"}
        result(db,request_id,"uncertain",provider)
        transition(db,incoming_id,"pre_accepting","uncertain")
        return {"state":"uncertain"}
    finally:
        db.close()


@frappe.whitelist(methods=["POST"])
def accept(request_id,sdp_answer):
    db=_db()
    try:
        data=_owned(db,request_id)
        merchant,recipient,phone=context(data["merchant"],data["recipient"])
        if opted_out(db,merchant,phone,recipient) or not audio_sdp(sdp_answer) or not renew_lease(db,request_id,frappe.session.user):
            frappe.throw("Call unavailable")
        initialize(db)
        row=db.execute("""SELECT id,answer_hash FROM incoming_test_calls
             WHERE request=? AND phone=? AND recipient=? AND state='pre_accepted'""",
             (request_id,phone,recipient)).fetchone()
        if not row or row[1]!=hashlib.sha256(sdp_answer.encode()).hexdigest() or not transition(db,row[0],"pre_accepted","accepting"):
            frappe.throw("Call unavailable")
        try:
            state,body=_request(phone,{"messaging_product":"whatsapp","call_id":data["provider_id"],
                 "action":"accept","session":{"sdp_type":"answer","sdp":sdp_answer}})
        except Exception:
            state,body="uncertain",None
        if ok(state,body) and transition(db,row[0],"accepting","accepted"):
            return {"state":"accepted"}
        result(db,request_id,"uncertain")
        transition(db,row[0],"accepting","uncertain")
        return {"state":"uncertain"}
    finally:
        db.close()


@frappe.whitelist(methods=["POST"])
def reject(merchant,recipient,incoming_id):
    merchant,recipient,phone=context(merchant,recipient)
    db=_db()
    try:
        provider=reserve_reject(db,incoming_id,merchant,phone,recipient)
        if not provider:
            return {"state":"unavailable"}
        try:
            state,data=_request(phone,{"messaging_product":"whatsapp","call_id":provider,"action":"reject"})
        except Exception:
            state,data="uncertain",None
        outcome="rejected" if ok(state,data) else "uncertain"
        transition(db,incoming_id,"rejecting",outcome)
        return {"state":outcome}
    finally:
        db.close()
