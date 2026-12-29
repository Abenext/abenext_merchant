"""WhatsApp inbound calling with explicit live mode and assigned agents; no PSTN bridge."""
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

def live_enabled():
    return chat.live_enabled() and frappe.conf.get("merchant_twilio_whatsapp_live_voice_enabled") in (1,"1",True)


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

def verified_root(c,form,recipient):
    sid=form.get("CallSid","")
    if not p.CA.fullmatch(sid):
        raise ValueError("Invalid call")
    record=get_json(c["account_sid"]+"/Calls/"+sid,c)
    if (record.get("sid")!=sid or record.get("account_sid")!=c["account_sid"]
        or record.get("direction")!="inbound" or record.get("from")!="whatsapp:"+recipient
        or record.get("to")!="whatsapp:"+c["business_number"]):
        raise ValueError("Call mismatch")
    return record

def pilot_agents(c,recipient,cfg):
    from .twilio_settings import read_private
    w=read_private("whatsapp.json")
    users=w.get("voice_test_agents") or [c["test_user"]]
    recipients=w.get("voice_test_recipients") or [c["test_recipient"]]
    if not isinstance(users,list) or not users or len(users)>10:
        return None,[]
    # Live calls are limited to uniquely registered merchant callers, not a test list.
    if live_enabled():
        match=chat.merchant_index([recipient]).get(recipient)
    else:
        if not isinstance(recipients,list) or recipient not in recipients or len(recipients)>20:
            return None,[]
        matches=[r.name for r in frappe.get_all("Master Data",fields=["name","cell_number","business_phone_number"])
            if recipient in {p.normalize(r.cell_number),p.normalize(r.business_phone_number)}]
        match=matches[0] if len(matches)==1 else None
    if not match:
        return None,[]
    doc=frappe.get_doc("Master Data",match)
    allowed=[]
    for user in dict.fromkeys(users):
        a=cfg.get("agents",{}).get(user,{})
        if user and user!="Guest" and a.get("enabled") is True and a.get("incoming") is True and c["business_number"] in a.get("numbers",[]) and frappe.db.exists("User",{"name":user,"enabled":1,"user_type":"System User"}) and frappe.has_permission("Master Data",ptype="read",doc=doc,user=user) and frappe.has_permission("Master Data",ptype="write",doc=doc,user=user):
            allowed.append(user)
    return doc.name,allowed

@frappe.whitelist(allow_guest=True,methods=["POST"])
def incoming():
    from . import twilio_whatsapp_slots as slots
    from .twilio_provider import NUMBER
    response=VoiceResponse()
    try:
        c,form=signed("incoming")
    except (ValueError,OSError,TypeError,KeyError):
        return chat.forbidden()
    caller=form.get("From","")
    recipient=caller[9:] if caller.startswith("whatsapp:") else ""
    configured=chat.chat_configured(c,"whatsapp") if live_enabled() else p.configured(c,"whatsapp")
    if not enabled() or not configured or not NUMBER.fullmatch(recipient) or recipient==c["business_number"] or form.get("To")!="whatsapp:"+c["business_number"] or not p.CA.fullmatch(form.get("CallSid","")):
        response.reject()
        return xml_response(response)
    reserved=False
    try:
        provider,cfg=settings()
        if provider["account_sid"]!=c["account_sid"]:
            raise ValueError("Account mismatch")
        from .voice_numbers import verified_numbers
        if c["business_number"] not in verified_numbers(provider,cfg):
            raise ValueError("Number unavailable")
        merchant,agents=pilot_agents(c,recipient,cfg)
        if not merchant or not agents:
            raise ValueError("Caller or agent unavailable")
        record=verified_root(c,form,recipient)
        stamp=int(parsedate_to_datetime(record["date_created"]).timestamp())
        if not 0<=int(time.time())-stamp<=120 or record.get("status") not in ("queued","ringing","in-progress"):
            raise ValueError("Call no longer incoming")
        online,counts=snapshot(agents,provider)
        available=[u for u in online if counts.get(u,1)<1]
        with p.store(chat.private()) as db:
            user=slots.reserve(db,c,merchant,recipient,form["CallSid"],stamp,available)
        if not user:
            response.reject(reason="busy")
            return xml_response(response)
        reserved=True
        opts=operational_settings()
        dial=response.dial(answer_on_bridge=True,timeout=opts["ring_timeout_seconds"],time_limit=opts["max_call_seconds"],
            action=c["public_origin"]+"/api/method/abenext_merchant.support.twilio_whatsapp_voice.result",method="POST")
        client=dial.client(identity(user))
        client.parameter(name="CallChannel",value="WhatsApp")
        client.parameter(name="WhatsAppCaller",value=recipient)
    except Exception:
        if reserved:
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
        from . import twilio_whatsapp_slots as slots
        root=form.get("CallSid","")
        if not p.CA.fullmatch(root):
            raise ValueError("Invalid call")
        with p.store(chat.private()) as db:
            owner=slots.owner(db,c,root)
        if not owner or not owner[0]:
            raise ValueError("Unknown call owner")
        user,merchant,recipient,prior=owner
        record=verified_root(c,form,recipient)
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
                or child.get("parent_call_sid")!=root or child.get("to")!="client:"+identity(user)
                or child.get("status")!="completed"):
                raise ValueError("Agent leg mismatch")
            duration=child.get("duration")
        with p.store(chat.private()) as db:
            changed=p.complete_call(db,c,root,status,duration)
        if changed:
            chat.notify_chat(c,merchant,"call")
    except Exception:
        return chat.Response("Retry later",status=503,content_type="text/plain")
    response=VoiceResponse()
    response.hangup()
    return xml_response(response)


def reconcile_pending():
    """Release only provider-confirmed ended WhatsApp call slots."""
    if not enabled():
        return {"checked":0,"released":0,"held":0}
    c=chat.config()
    configured=chat.chat_configured(c,"whatsapp") if live_enabled() else p.configured(c,"whatsapp")
    if not configured:
        return {"checked":0,"released":0,"held":0}
    with p.store(chat.private()) as db:
        return p.reconcile_calls(db,c,get_json)
