"""Isolated, explicitly enabled Twilio WhatsApp text pilot."""
from email.utils import parsedate_to_datetime
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request,build_opener
import base64
import json
import frappe
from werkzeug.wrappers import Response
from .twilio_provider import load_config,get_json,NoRedirect,NUMBER
from .twilio_settings import read_private,base_url
from . import twilio_whatsapp_store as p
from . import twilio_whatsapp_media as media

def media_enabled():
    return frappe.conf.get("merchant_twilio_whatsapp_media_enabled") in (1,"1",True)

def private():
    return frappe.get_site_path("private")

def enabled(channel):
    return channel=="whatsapp" and frappe.conf.get("merchant_twilio_whatsapp_chat_pilot_enabled") in (1,"1",True)

def config():
    provider=load_config(private())
    w=read_private("whatsapp.json")
    if not provider or not w.get("sender_sid") or not NUMBER.fullmatch(w.get("number","")):
        return {}
    return dict(provider,business_number=w["number"],whatsapp_sender=w["number"],
                public_origin=base_url(),test_user=w.get("test_user"),test_recipient=w.get("test_recipient"))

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


def notify_chat(c, merchant, kind):
    """Best-effort private invalidation only; history RPC rechecks access."""
    try:
        if not enabled("whatsapp") or binding(c,c.get("test_user"))!=merchant:
            return
        frappe.publish_realtime("abenext_twilio_whatsapp_changed",
            {"kind":kind}, user=c["test_user"])
    except Exception:
        # A socket outage must not undo persisted messages or cause a resend.
        pass


def xml(body="<Response/>"):
    return Response(body,content_type="application/xml",headers={"Cache-Control":"no-store"})


def forbidden():
    return Response("Forbidden",status=403,content_type="text/plain")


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
            body="[Attachment received]"
    except Exception:
        return Response("Retry later",status=503,content_type="text/plain")
    with p.store(private()) as db:
        inserted=p.inbound(db,c,merchant,channel,sid,body,stamp)
        items=media.media_from_form(c,data) if media_enabled() else []
        if items:
            media.bind_media(db,c,sid,items,merchant)
    if inserted or items:
        notify_chat(c,merchant,"incoming")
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
        changed=p.receipt(db,c,data.get("MessageSid"),channel,data.get("MessageStatus"))
    if changed:
        merchant=binding(c,c.get("test_user"))
        if merchant:
            notify_chat(c,merchant,"receipt")
    return xml()


def transport(c,channel,body,media_url=None):
    # No retries; a timeout or malformed response leaves an unresolved durable hold.
    auth=base64.b64encode((c["account_sid"]+":"+c["auth_token"]).encode()).decode()
    fields={"From":p.channel_address(channel,c["business_number"]),
        "To":p.channel_address(channel,c["test_recipient"]),
        "StatusCallback":p.callback(c,"message_status")}
    if media_url:
        fields["MediaUrl"]=media_url
    else:
        fields["Body"]=body
    data=urlencode(fields).encode()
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
                and record.get("to")==p.channel_address(channel,c["test_recipient"])
                and record.get("from")==p.channel_address(channel,c["business_number"])):
                return "accepted",sid
    except HTTPError as e:
        if e.code in (400,401,403,404,422):
            return "rejected",None
    except Exception:
        pass
    return "uncertain",None


@frappe.whitelist(methods=["POST"])
def send_text(merchant,channel,body,request_id):
    if channel != "whatsapp":
        frappe.throw("Invalid channel")
    c=context(merchant,channel,True)
    with p.store(private()) as db:
        new,state=p.claim_message(db,c,merchant,frappe.session.user,channel,body,request_id)
        if not new:
            return {"status":state,"duplicate":True}
        state,sid=transport(c,channel,body)
        p.finish_message(db,c,request_id,state,sid)
    notify_chat(c,merchant,"outgoing")
    return {"status":state,"duplicate":False}



@frappe.whitelist(methods=["POST"])
def recent():
    c=config()
    if not enabled("whatsapp") or not p.configured(c,"whatsapp"):
        return {"allowed":False}
    merchant=binding(c,frappe.session.user)
    return {"allowed":bool(merchant),"merchant":merchant,"recipient":c["test_recipient"] if merchant else None}

@frappe.whitelist(methods=["POST"])
def history(merchant):
    c=context(merchant,"whatsapp")
    with p.store(private()) as db:
        data=p.history(db,c,merchant,"whatsapp")
        data["can_send"]=p.can_send(db,c,merchant,"whatsapp") and binding(c,frappe.session.user,True)==merchant
        data["attachments"]=media.attachments(db,c,merchant,"whatsapp") if media_enabled() else []
        data["can_send_media"]=data["can_send"] and outgoing_media_enabled()
        data["can_record"]=data["can_send_media"] and recording_enabled()
        return data


@frappe.whitelist(methods=["GET"])
def download_media(merchant,message_id,media_id):
    if not media_enabled():
        frappe.throw("Attachments disabled",frappe.PermissionError)
    c=context(merchant,"whatsapp")
    try:
        with p.store(private()) as db:
            path,mime=media.media_path(db,c,merchant,"whatsapp",message_id,media_id)
        data=media.download(c,path,mime)
    except Exception:
        frappe.throw("Attachment unavailable or failed security checks")
    return Response(data,content_type="application/octet-stream",headers={
        "Content-Disposition":"attachment; filename=whatsapp"+media.MIME[mime],
        "X-Content-Type-Options":"nosniff","Cache-Control":"private, no-store"})


def outgoing_media_enabled():
    return media_enabled() and frappe.conf.get("merchant_twilio_whatsapp_outgoing_media_enabled") in (1,"1",True)

def recording_enabled():
    return frappe.conf.get("merchant_twilio_whatsapp_recording_enabled") in (1,"1",True)

@frappe.whitelist(methods=["POST"])
def send_media(merchant,request_id,voice_note="0"):
    import hashlib
    from . import twilio_whatsapp_upload as upload
    from .media_api import valid_content,scan
    if not outgoing_media_enabled():
        frappe.throw("Outgoing attachments disabled",frappe.PermissionError)
    c=context(merchant,"whatsapp",True)
    if not p.REQUEST.fullmatch(request_id or ""):
        frappe.throw("Invalid request ID")
    file=frappe.request.files.get("file")
    if not file:
        frappe.throw("Attachment required")
    mime=str(file.mimetype or "").split(";")[0].lower()
    data=file.stream.read(upload.MAX_BYTES+1)
    try:
        if str(voice_note)=="1":
            if not recording_enabled():
                raise ValueError("Recording disabled")
            from .voice import normalize_recording
            data=normalize_recording(data,mime,scan)
            mime="audio/ogg"
        if not valid_content(data,mime):
            raise ValueError("Invalid attachment")
        if mime.startswith("image/") and len(data)>5*1024*1024:
            raise ValueError("Image too large")
        scan(data)
    except ValueError:
        frappe.throw("Attachment format, size or security check failed")
    description="[Attachment: "+mime+"; "+hashlib.sha256(data).hexdigest()+"]"
    with p.store(private()) as db:
        new,state=p.claim_message(db,c,merchant,frappe.session.user,"whatsapp",description,request_id)
        if not new:
            return {"status":state,"duplicate":True}
        try:
            token=upload.stage(db,c,merchant,request_id,mime,data)
        except Exception:
            p.finish_message(db,c,request_id,"rejected")
            return {"status":"rejected","duplicate":False}
        url=c["public_origin"]+"/api/method/abenext_merchant.support.twilio_whatsapp_chat.fetch_staged_media?"+urlencode({"token":token})
        state,sid=transport(c,"whatsapp",None,media_url=url)
        p.finish_message(db,c,request_id,state,sid)
    notify_chat(c,merchant,"outgoing")
    return {"status":state,"duplicate":False}

@frappe.whitelist(allow_guest=True,methods=["GET","HEAD"])
def fetch_staged_media(token=None):
    from . import twilio_whatsapp_upload as upload
    if not outgoing_media_enabled() or not enabled("whatsapp"):
        return Response(status=404)
    try:
        c=config()
        if not p.configured(c,"whatsapp"):
            return Response(status=404)
        merchant=binding(c,c["test_user"],True)
        if not merchant:
            return Response(status=404)
        with p.store(private()) as db:
            row=upload.retrieve(db,c,token,merchant)
        if not row or row[0] not in media.MIME:
            return Response(status=404)
        mime,data=row
        return Response(data if frappe.request.method!="HEAD" else b"",content_type=mime,headers={
            "Content-Length":str(len(data)), "Cache-Control":"private, no-store",
            "Referrer-Policy":"no-referrer","X-Content-Type-Options":"nosniff",
            "Content-Disposition":"attachment; filename=attachment"+media.MIME[mime]})
    except Exception:
        return Response(status=404)

def purge_staged_media():
    """Periodic cleanup; do not create a database on unconfigured sites."""
    from . import twilio_whatsapp_upload as upload
    from .twilio_provider import config_dir
    try:
        if not (config_dir(private())/"whatsapp-chat-pilot.sqlite3").is_file():
            return
    except (OSError,ValueError):
        return
    with p.store(private()) as db:
        upload.purge(db)
