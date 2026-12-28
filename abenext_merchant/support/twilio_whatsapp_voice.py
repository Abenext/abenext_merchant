"""WhatsApp inbound pilot. Reuses registered voice devices; no PSTN bridge."""
import frappe
from . import twilio_whatsapp_chat as chat
from . import twilio_whatsapp_store as p
from .voice_access import settings, identity
from .voice_webhooks import xml_response
from .voice_settings import operational_settings
from .voice_presence import snapshot
from .twilio_provider import get_json
from email.utils import parsedate_to_datetime
import time
from twilio.twiml.voice_response import VoiceResponse

def enabled():
    return frappe.conf.get("merchant_twilio_whatsapp_voice_pilot_enabled") in (1,"1",True)

def signed(endpoint):
    from twilio.request_validator import RequestValidator
    c=chat.config()
    req=frappe.request
    if not c or req.method!="POST" or req.query_string or req.mimetype!="application/x-www-form-urlencoded" or req.content_length is None or req.content_length>65536:
        raise ValueError("Invalid request")
    form=req.form
    url=c["public_origin"]+"/api/method/abenext_merchant.support.twilio_whatsapp_voice."+endpoint
    if len(form)>150 or any(len(form.getlist(k))!=1 for k in form) or form.get("AccountSid")!=c["account_sid"] or not RequestValidator(c["auth_token"]).validate(url,form,req.headers.get("X-Twilio-Signature","")):
        raise ValueError("Invalid signature")
    return c,form

def verified_root(c,form):
    sid=form.get("CallSid","")
    if not p.CA.fullmatch(sid):
        raise ValueError("Invalid call")
    record=get_json(c["account_sid"]+"/Calls/"+sid,c)
    if (record.get("sid")!=sid or record.get("account_sid")!=c["account_sid"]
        or record.get("direction")!="inbound" or record.get("from")!="whatsapp:"+c["test_recipient"]
        or record.get("to")!="whatsapp:"+c["business_number"]):
        raise ValueError("Call mismatch")
    return record

def log_incoming(c,merchant,root,stamp,state):
    with p.store(chat.private()) as db:
        with db:
            return db.execute("""INSERT OR IGNORE INTO calls VALUES(?,?,?,?,?,?,?,?,NULL)""",
                (p.scope(c),root,merchant,c["test_recipient"],"Incoming",c["test_user"],stamp,state)).rowcount==1

@frappe.whitelist(allow_guest=True,methods=["POST"])
def incoming():
    response=VoiceResponse()
    try:
        c,form=signed("incoming")
    except (ValueError,OSError,TypeError,KeyError):
        return chat.forbidden()
    if not enabled() or not p.configured(c,"whatsapp") or form.get("From")!="whatsapp:"+c["test_recipient"] or form.get("To")!="whatsapp:"+c["business_number"] or not p.CA.fullmatch(form.get("CallSid","")):
        response.reject()
        return xml_response(response)
    merchant=None
    logged=False
    try:
        record=verified_root(c,form)
        stamp=int(parsedate_to_datetime(record["date_created"]).timestamp())
        if not 0<=int(time.time())-stamp<=120 or record.get("status") not in ("queued","ringing","in-progress"):
            raise ValueError("Call no longer incoming")
        merchant=chat.binding(c,c["test_user"],True)
        if not merchant:
            raise ValueError("Merchant unavailable")
        provider,cfg=settings()
        if provider["account_sid"]!=c["account_sid"]:
            raise ValueError("Account mismatch")
        user=c["test_user"]
        assignment=cfg.get("agents",{}).get(user,{})
        # Pilot limited to the one explicitly authorized chat user and merchant.
        if not chat.binding(c,user,True) or assignment.get("enabled") is not True or assignment.get("incoming") is not True or c["business_number"] not in assignment.get("numbers",[]):
            raise ValueError("Assignment unavailable")
        from .voice_numbers import verified_numbers
        if c["business_number"] not in verified_numbers(provider,cfg):
            raise ValueError("Number unavailable")
        online,counts=snapshot([user],provider)
        if user not in online or counts.get(user,1)>=1:
            log_incoming(c,merchant,form["CallSid"],stamp,"busy")
            chat.notify_chat(c,merchant,"call")
            response.reject(reason="busy")
            return xml_response(response)
        opts=operational_settings()
        logged=log_incoming(c,merchant,form["CallSid"],stamp,"initiated")
        if not logged:
            response.reject(reason="busy")
            return xml_response(response)
        chat.notify_chat(c,merchant,"call")
        dial=response.dial(answer_on_bridge=True,timeout=opts["ring_timeout_seconds"],time_limit=opts["max_call_seconds"],
            action=c["public_origin"]+"/api/method/abenext_merchant.support.twilio_whatsapp_voice.result",method="POST")
        client=dial.client(identity(user))
        client.parameter(name="CallChannel",value="WhatsApp")
        client.parameter(name="WhatsAppCaller",value=c["test_recipient"])
    except Exception:
        if logged:
            with p.store(chat.private()) as db:
                p.complete_call(db,c,form["CallSid"],"failed",None)
        response=VoiceResponse()
        response.reject(reason="busy")
    return xml_response(response)

@frappe.whitelist(allow_guest=True,methods=["POST"])
def result():
    try:
        c,form=signed("result")
    except (ValueError,OSError,TypeError,KeyError):
        return chat.forbidden()
    try:
        record=verified_root(c,form)
        root=form["CallSid"]
        status=form.get("DialCallStatus")
        leg=form.get("DialCallSid","")
        duration=None
        if status not in p.TERMINAL:
            raise ValueError("Invalid outcome")
        if status=="completed":
            if not p.CA.fullmatch(leg):
                raise ValueError("Missing agent leg")
            child=get_json(c["account_sid"]+"/Calls/"+leg,c)
            if (child.get("sid")!=leg or child.get("account_sid")!=c["account_sid"]
                or child.get("parent_call_sid")!=root or child.get("to")!="client:"+identity(c["test_user"])
                or child.get("status")!="completed"):
                raise ValueError("Agent leg mismatch")
            duration=child.get("duration")
        with p.store(chat.private()) as db:
            changed=p.complete_call(db,c,root,status,duration)
        if changed:
            merchant=chat.binding(c,c["test_user"])
            if merchant:
                chat.notify_chat(c,merchant,"call")
    except Exception:
        return chat.Response("Retry later",status=503,content_type="text/plain")
    response=VoiceResponse()
    response.hangup()
    return xml_response(response)
