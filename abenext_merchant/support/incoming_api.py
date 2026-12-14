"""Incoming test call RPCs. Explicit staff actions only."""
import hashlib
import frappe
from .call_runtime_api import _test_context,_request,_owned
from .chat_api import _enabled
from .chat_store import opted_out
from .inbox import open_store
from .call_signals import result,renew_lease,audio_sdp
from .incoming_calls import get_offer,reserve,transition,reserve_reject,initialize,ringing,notification_target
from .chat_store import registered_number,matching_merchants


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

@frappe.whitelist(methods=["GET"])
def pending():
    """Return a current test-call notice only to staff who can read its Master Data."""
    if frappe.session.user=="Guest" or not (
        frappe.session.user=="Administrator" or
        set(frappe.get_roles()) & {"Ariipay","System Manager"}
    ):
        return {"call":None}
    flags=("chat","calling_check","call_signaling","call_browser","call_incoming","ingress","worker")
    if not all(_enabled("merchant_whatsapp_"+key+"_enabled") for key in flags):
        return {"call":None}
    test=registered_number(frappe.conf.get("merchant_whatsapp_call_test_recipient"))
    phone=str(frappe.conf.get("merchant_whatsapp_phone_number_id") or "")
    if not test or not phone:
        return {"call":None}
    rows=frappe.get_list("Master Data",fields=[
        "name","cell_number","business_phone_number","business_dba",
        "corporate_name","first_name","last_name"],limit_page_length=5000)
    merchant=notification_target(rows,test)
    if not merchant:
        return {"call":None}
    doc=frappe.get_doc("Master Data",merchant)
    doc.check_permission("read")
    db=_db()
    try:
        if opted_out(db,merchant,phone,test):
            return {"call":None}
        item=ringing(db,merchant,phone,test)
        if not item:
            return {"call":None}
        row=next((r for r in rows if r["name"]==merchant),{})
        customer=(row.get("business_dba") or row.get("corporate_name") or
                  " ".join(x for x in (row.get("first_name"),row.get("last_name")) if x) or merchant)
        return {"call":{"id":item["id"],"expires":item["expires"],
                        "merchant":merchant,"recipient":test,"customer_name":customer}}
    finally:
        db.close()
