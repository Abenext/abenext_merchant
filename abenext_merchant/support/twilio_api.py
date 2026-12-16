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
from . import twilio_extras as x
from . import twilio_support as support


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
            "recording":bool(allowed and enabled("voice") and enabled("recording") and p.configured(c,"voice")),
            "media":bool(allowed and enabled("media")),
            "recording_playback":bool(allowed and enabled("voice") and enabled("recording_playback")),
            "number":c.get("test_recipient") if bound and merchant==bound else None}


@frappe.whitelist(methods=["POST"])
def voice_token():
    c=config()
    actor=frappe.session.user
    if not enabled("voice") or not p.configured(c,"voice") or not binding(c,actor,True):
        frappe.throw("Voice pilot is unavailable",frappe.PermissionError)
    return {"token":p.make_voice_token(c,actor)}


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
    if not p.validate_form(c,method,form,req.headers.get("X-Twilio-Signature","")):
        raise ValueError("Invalid signature or account")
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
    if not p.verified_call(c,data,direction,get_json):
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
        inserted=p.inbound(db,c,merchant,channel,sid,body,stamp)
        if enabled("media") and inserted:
            x.bind_media(db,c,sid,x.media_from_form(c,data))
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
        x.augment_history(db,c,merchant,frappe.session.user,data)
        data["attachments"]=x.attachments(db,c,merchant,channel) if enabled("media") and channel in {"sms","whatsapp"} else []
        data["support_suggestion"]={}
        if channel=="whatsapp" and enabled("support_menu"):
            data["support_suggestion"]=support.suggestion(db,c,merchant) or support.queued_review(db,c,merchant)
            if enabled("tasks"):
                data["support_suggestion"].pop("task_subject",None)
                from . import twilio_tasks
                data["support_tasks"]=twilio_tasks.task_links(db,c,merchant)
        return data


def reconcile():
    """Bench-only, read-only provider recovery of terminal calls."""
    if frappe.session.user!="Administrator":
        raise PermissionError("Administrator required")
    c=config()
    if not p.configured(c,"voice"):
        return {"configured":False}
    with p.store(private()) as db:
        return p.reconcile_calls(db,c,get_json)


@frappe.whitelist(methods=["POST"])
def save_call_note(merchant,call_sid,note):
    c=context(merchant,"voice",True)
    with p.store(private()) as db:
        x.save_note(db,c,merchant,frappe.session.user,call_sid,note)
    return {"saved":True}


@frappe.whitelist(methods=["GET"])
def download_media(merchant,channel,message_id,media_id):
    if not enabled("media") or channel not in {"sms","whatsapp"}:
        frappe.throw("Attachments disabled")
    c=context(merchant,channel)
    try:
        with p.store(private()) as db:
            path,mime=x.media_path(db,c,merchant,channel,message_id,media_id)
        data=x.download(c,path,mime)
    except Exception:
        frappe.throw("Attachment unavailable or failed security checks")
    return Response(data,content_type="application/octet-stream",headers={
        "Content-Disposition":"attachment; filename=attachment"+x.MIME[mime],
        "X-Content-Type-Options":"nosniff","Cache-Control":"private, no-store"})


@frappe.whitelist(methods=["POST"])
def start_recording(merchant,call_sid,consent=0):
    if not enabled("recording") or str(consent)!="1":
        frappe.throw("Recording is disabled or consent has not been confirmed")
    c=context(merchant,"voice",True)
    actor=frappe.session.user
    # The CRM uses the server-bound parent call, not a browser-supplied arbitrary
    # account call. The SDK may expose a child SID, so resolve the unique active
    # local row and verify its live provider state.
    with p.store(private()) as db:
        row=db.execute("""SELECT sid FROM calls WHERE scope=? AND merchant=? AND recipient=? AND actor=?
            AND state NOT IN ('completed','busy','failed','no-answer','canceled')""",
            (p.scope(c),merchant,c["test_recipient"],actor)).fetchall()
        if len(row)!=1:
            frappe.throw("No uniquely active pilot call")
        sid=row[0][0]
        if not p.CA.fullmatch(call_sid or ""):
            frappe.throw("Invalid browser call SID")
        # Verify a child belongs to this parent and is connected.
        if call_sid!=sid:
            child=get_json(c["account_sid"]+"/Calls/"+call_sid,c)
            if (child.get("sid")!=call_sid or child.get("account_sid")!=c["account_sid"]
                    or child.get("parent_call_sid")!=sid or child.get("status")!="in-progress"):
                frappe.throw("Browser call does not match the active pilot call")
        if not x.verified_recording_call(c,sid,get_json):
            frappe.throw("Provider has not confirmed an active call")
        if not x.claim_recording(db,c,merchant,actor,sid,True):
            frappe.throw("Recording already requested; reconcile before retrying")
        state,rsid=x.recording_request(c,sid)
        x.set_recording(db,c,sid,"starting",state,rsid)
        return {"status":state,"call_sid":sid}


@frappe.whitelist(methods=["POST"])
def stop_recording(merchant,call_sid):
    # Permit explicit stop after the feature flag is switched off.
    c=config()
    actor=frappe.session.user
    if binding(c,actor,True)!=merchant or not merchant:
        frappe.throw("Not permitted",frappe.PermissionError)
    with p.store(private()) as db:
        x.initialize(db)
        x.call_row(db,c,merchant,actor,call_sid)
        row=db.execute("SELECT recording_sid,state FROM recording_control WHERE scope=? AND call_sid=? AND actor=?",
                       (p.scope(c),call_sid,actor)).fetchone()
        if not row or row[1]!="recording" or not x.RE.fullmatch(row[0] or ""):
            frappe.throw("Recording state requires review in Twilio Console")
        if not x.set_recording(db,c,call_sid,"recording","stopping"):
            frappe.throw("Recording stop already requested")
        state,rsid=x.recording_request(c,call_sid,row[0])
        if state!="stopped":
            state="uncertain"
        x.set_recording(db,c,call_sid,"stopping",state,rsid)
        return {"status":state}


@frappe.whitelist(methods=["GET"])
def recording_download(merchant,call_sid):
    if not enabled("recording_playback"):
        frappe.throw("Recording download disabled")
    c=context(merchant,"voice")
    try:
        with p.store(private()) as db:
            path=x.recording_resource(db,c,merchant,frappe.session.user,call_sid,get_json)
        data=x.recording_audio(c,path)
    except Exception:
        frappe.throw("Recording not ready or failed security checks")
    return Response(data,content_type="application/octet-stream",headers={
        "Content-Disposition":"attachment; filename=call-recording.mp3",
        "X-Content-Type-Options":"nosniff","Cache-Control":"private, no-store"})


@frappe.whitelist(methods=["POST"])
def support_task_draft(merchant,message_id):
    if enabled("tasks"):
        frappe.throw("Automatic task mode is enabled; review its task history instead")
    if not enabled("support_menu"):
        frappe.throw("Support menu disabled")
    c=context(merchant,"whatsapp",True)
    if not frappe.has_permission("Merchant Follow Up Task",ptype="create"):
        frappe.throw("Task creation not permitted",frappe.PermissionError)
    with p.store(private()) as db:
        info=support.draft(db,c,merchant,message_id)
    doc=frappe.get_doc("Master Data",merchant)
    return {"master_data":doc.name,"mid_number":doc.mid_number,"task_name":info["subject"]}
