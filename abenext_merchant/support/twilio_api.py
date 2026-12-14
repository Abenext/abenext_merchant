"""Test-only Twilio endpoints. Signed provider ingress, explicit user actions."""
from email.utils import parsedate_to_datetime
import time
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request,build_opener
import base64
import json

import frappe
from werkzeug.wrappers import Response
from .twilio_provider import load_config,get_json,NoRedirect
from . import twilio_pilot as p


def private():
    return frappe.get_site_path("private")


def enabled(channel):
    return frappe.conf.get("merchant_twilio_"+channel+"_enabled") in (1,"1",True)


def config():
    return load_config(private())


def permitted_user(c,user):
    return bool(user and user!="Guest" and user==c.get("test_user")
        and frappe.db.exists("User",{"name":user,"enabled":1,"user_type":"System User"})
        and (user=="Administrator" or set(frappe.get_roles(user))&{"Ariipay","System Manager"}))


def binding(c,user,write=False):
    if not permitted_user(c,user):
        return None
    number=c.get("test_recipient")
    if not number:
        return None
    rows=frappe.get_all("Master Data",fields=["name","cell_number","business_phone_number"])
    matches=[r.name for r in rows if number in {p.normalize(r.cell_number),p.normalize(r.business_phone_number)}]
    if len(matches)!=1:
        return None
    doc=frappe.get_doc("Master Data",matches[0])
    if not frappe.has_permission("Master Data",ptype="read",doc=doc,user=user):
        return None
    if write and not frappe.has_permission("Master Data",ptype="write",doc=doc,user=user):
        return None
    return doc.name


def context(merchant,channel,write=False):
    c=config()
    if not enabled(channel) or not p.configured(c,channel):
        frappe.throw("Twilio pilot is disabled or not configured")
    if binding(c,frappe.session.user,write)!=merchant or not merchant:
        frappe.throw("Only the authorized test merchant is available",frappe.PermissionError)
    return c


@frappe.whitelist(methods=["GET"])
def readiness(merchant=None):
    c=config()
    actor=frappe.session.user
    allowed=permitted_user(c,actor)
    bound=binding(c,actor) if allowed else None
    return {"authorized":allowed,"matched":bool(bound and merchant==bound),
            "voice":bool(allowed and enabled("voice") and p.configured(c,"voice")),
            "sms":bool(allowed and enabled("sms") and p.configured(c,"sms")),
            "whatsapp":bool(allowed and enabled("whatsapp") and p.configured(c,"whatsapp")),
            "number":c.get("test_recipient") if bound and merchant==bound else None}


@frappe.whitelist(methods=["POST"])
def voice_token():
    c=config()
    actor=frappe.session.user
    if not enabled("voice") or not p.configured(c,"voice") or not binding(c,actor,True):
        frappe.throw("Voice pilot is unavailable",frappe.PermissionError)
    from twilio.jwt.access_token import AccessToken
    from twilio.jwt.access_token.grants import VoiceGrant
    token=AccessToken(c["account_sid"],c["api_key_sid"],c["api_key_secret"],
                      identity=p.identity(c["account_sid"],actor),ttl=300)
    token.add_grant(VoiceGrant(outgoing_application_sid=c["twiml_app_sid"],incoming_allow=True))
    jwt=token.to_jwt()
    return {"token":jwt.decode() if isinstance(jwt,bytes) else jwt}


@frappe.whitelist(methods=["POST"])
def prepare_call(merchant):
    c=context(merchant,"voice",True)
    with p.store(private()) as db:
        return {"ticket":p.issue_ticket(db,c,merchant,frappe.session.user)}


def signed(method):
    c=config()
    if not c or not c.get("public_origin"):
        raise ValueError("Not configured")
    req=frappe.request
    if (req.method!="POST" or req.query_string or req.mimetype!="application/x-www-form-urlencoded"
            or req.content_length is None or req.content_length>65536):
        raise ValueError("Invalid request")
    form=req.form
    if len(form)>150 or any(len(form.getlist(k))!=1 for k in form):
        raise ValueError("Ambiguous request")
    from twilio.request_validator import RequestValidator
    if not RequestValidator(c["auth_token"]).validate(p.callback(c,method),form,req.headers.get("X-Twilio-Signature","")):
        raise ValueError("Invalid signature")
    data=form.to_dict()
    if data.get("AccountSid")!=c["account_sid"]:
        raise ValueError("Unexpected account")
    return c,data


def xml(body="<Response/>"):
    return Response(body,content_type="application/xml",headers={"Cache-Control":"no-store"})


def forbidden():
    return Response("Forbidden",status=403,content_type="text/plain")


@frappe.whitelist(allow_guest=True,methods=["POST"])
def voice(**kwargs):
    try:
        c,data=signed("voice")
    except (ValueError,OSError,ImportError,KeyError,TypeError):
        return forbidden()
    if not enabled("voice") or not p.configured(c,"voice"):
        return xml(p.voice_xml())
    actor=c["test_user"]
    merchant=binding(c,actor,True)
    if not merchant:
        return xml(p.voice_xml())
    if data.get("From")=="client:"+p.identity(c["account_sid"],actor):
        direction="Outgoing"
    elif data.get("From")==c["test_recipient"] and data.get("To")==c["business_number"]:
        direction="Incoming"
    else:
        return xml(p.voice_xml())
    with p.store(private()) as db:
        if not p.claim_call(db,c,data,merchant,actor,direction):
            return xml(p.voice_xml())
    return xml(p.voice_xml(c,direction,actor))


@frappe.whitelist(allow_guest=True,methods=["POST"])
def call_done(**kwargs):
    try:
        c,data=signed("call_done")
    except (ValueError,OSError,ImportError,KeyError,TypeError):
        return forbidden()
    # Permit signed terminal callbacks even after the live flag is disabled.
    with p.store(private()) as db:
        p.complete_call(db,c,data.get("CallSid"),data.get("DialCallStatus"),data.get("DialCallDuration"))
    return xml("<Response><Hangup/></Response>")


@frappe.whitelist(allow_guest=True,methods=["POST"])
def message(**kwargs):
    try:
        c,data=signed("message")
    except (ValueError,OSError,ImportError,KeyError,TypeError):
        return forbidden()
    channel="whatsapp" if data.get("To","").startswith("whatsapp:") else "sms"
    if not enabled(channel) or not p.configured(c,channel):
        return forbidden()
    if (data.get("To")!=p.channel_address(channel,c["business_number"])
            or data.get("From")!=p.channel_address(channel,c["test_recipient"])):
        return xml()
    merchant=binding(c,c["test_user"],True)
    sid=data.get("MessageSid","")
    if not merchant or not p.SM.fullmatch(sid):
        return xml()
    # Use provider creation timestamp, not retry arrival time, for the 24h window.
    try:
        record=get_json(c["account_sid"]+"/Messages/"+sid,c)
        if (record.get("sid")!=sid or record.get("account_sid")!=c["account_sid"]
            or record.get("direction")!="inbound" or record.get("from")!=data.get("From")
            or record.get("to")!=data.get("To")):
            return forbidden()
        stamp=int(parsedate_to_datetime(record["date_created"]).timestamp())
        if not 0<stamp<=int(time.time())+60:
            return forbidden()
        body=record.get("body") or ""
        if not isinstance(body,str) or len(body)>4096:
            return forbidden()
        if not body.strip() and str(data.get("NumMedia","0"))!="0":
            body="[Media received — attachment review not enabled]"
    except Exception:
        return Response("Retry later",status=503,content_type="text/plain")
    with p.store(private()) as db:
        p.inbound(db,c,merchant,channel,sid,body,stamp)
    return xml()


@frappe.whitelist(allow_guest=True,methods=["POST"])
def message_status(**kwargs):
    try:
        c,data=signed("message_status")
    except (ValueError,OSError,ImportError,KeyError,TypeError):
        return forbidden()
    channel="whatsapp" if data.get("To","").startswith("whatsapp:") else "sms"
    if (data.get("From")!=p.channel_address(channel,c.get("business_number",""))
            or data.get("To")!=p.channel_address(channel,c.get("test_recipient",""))):
        return xml()
    with p.store(private()) as db:
        p.receipt(db,c,data.get("MessageSid"),channel,data.get("MessageStatus"))
    return xml()


def transport(c,channel,body):
    # No retries; a timeout or malformed response leaves an unresolved durable hold.
    auth=base64.b64encode((c["account_sid"]+":"+c["auth_token"]).encode()).decode()
    data=urlencode({"From":p.channel_address(channel,c["business_number"]),
        "To":p.channel_address(channel,c["test_recipient"]),"Body":body,
        "StatusCallback":p.callback(c,"message_status")}).encode()
    req=Request("https://api.twilio.com/2010-04-01/Accounts/"+c["account_sid"]+"/Messages.json",
                data=data,headers={"Authorization":"Basic "+auth,
                "Content-Type":"application/x-www-form-urlencoded","Accept":"application/json"})
    try:
        with build_opener(NoRedirect()).open(req,timeout=20) as r:
            raw=r.read(262145)
            if len(raw)>262144:
                return "uncertain",None
            record=json.loads(raw)
            sid=record.get("sid","")
            if (p.SM.fullmatch(sid) and record.get("account_sid")==c["account_sid"]
                and record.get("to")==p.channel_address(channel,c["test_recipient"])):
                return "accepted",sid
    except HTTPError as e:
        if e.code in (400,401,403,404,422):
            return "rejected",None
    except Exception:
        pass
    return "uncertain",None


@frappe.whitelist(methods=["POST"])
def send_text(merchant,channel,body,request_id):
    if channel not in {"sms","whatsapp"}:
        frappe.throw("Invalid channel")
    c=context(merchant,channel,True)
    with p.store(private()) as db:
        new,state=p.claim_message(db,c,merchant,frappe.session.user,channel,body,request_id)
        if not new:
            return {"status":state,"duplicate":True}
        state,sid=transport(c,channel,body)
        p.finish_message(db,c,request_id,state,sid)
        return {"status":state,"duplicate":False}


@frappe.whitelist(methods=["GET"])
def history(merchant,channel="whatsapp"):
    if channel not in {"sms","whatsapp","voice"}:
        frappe.throw("Invalid channel")
    c=context(merchant,channel)
    with p.store(private()) as db:
        data=p.history(db,c,merchant,channel)
        data["can_send"]=channel!="voice" and p.can_send(db,c,merchant,channel) and binding(c,frappe.session.user,True)==merchant
        return data
