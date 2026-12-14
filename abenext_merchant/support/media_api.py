"""Scoped, opt-in attachment transfer. No public file URLs or inline active content."""
import hashlib
import os
import re
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

import frappe
import requests
from werkzeug.wrappers import Response

from .chat_api import _enabled,_context
from .chat_store import claim_send,finish_send,opted_out,window_open
from .inbox import open_store
from .task_bridge import read_event

MAX_BYTES=10*1024*1024
TYPES={"image/jpeg":("image",".jpg"),"image/png":("image",".png"),
       "application/pdf":("document",".pdf"),"audio/ogg":("audio",".ogg"),
       "audio/mpeg":("audio",".mp3"),"video/mp4":("video",".mp4")}


def _credentials():
    version=str(frappe.conf.get("merchant_whatsapp_graph_version") or "")
    token=frappe.conf.get("merchant_whatsapp_access_token")
    if not re.fullmatch(r"v[0-9]{1,3}\.[0-9]{1,2}",version) or not isinstance(token,str) or not token:
        frappe.throw("WhatsApp provider is not configured")
    return version,{"Authorization":"Bearer "+token}


def valid_url(url):
    try:
        p=urlsplit(url)
        return (p.scheme=="https" and p.hostname in {"lookaside.fbsbx.com","graph.facebook.com"}
            and p.port in (None,443) and not p.username and not p.password and not p.fragment)
    except (ValueError,TypeError):
        return False


def valid_content(data,mime):
    if not data or len(data)>MAX_BYTES or mime not in TYPES:
        return False
    return {"image/jpeg":lambda:data.startswith(b"\xff\xd8\xff"),
            "image/png":lambda:data.startswith(b"\x89PNG\r\n\x1a\n"),
            "application/pdf":lambda:data.startswith(b"%PDF-"),
            "audio/ogg":lambda:data.startswith(b"OggS") and b"OpusHead" in data[:512],
            "audio/mpeg":lambda:data.startswith(b"ID3") or (len(data)>2 and data[0]==255 and data[1]&224==224),
            "video/mp4":lambda:len(data)>12 and data[4:8]==b"ftyp"}[mime]()


def scan(data):
    # Fail closed when malware scanner is not installed or errors. No shell execution.
    with tempfile.NamedTemporaryFile(mode="wb",prefix="merchant-wa-") as f:
        f.write(data)
        f.flush()
        try:
            result=subprocess.run(["clamscan","--no-summary",f.name],stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL,timeout=30,check=False)
        except (OSError,subprocess.TimeoutExpired):
            raise ValueError("Attachment scanner unavailable")
        if result.returncode!=0:
            raise ValueError("Attachment rejected by security scan")


def _read_bounded(response):
    data=bytearray()
    for chunk in response.iter_content(65536):
        data.extend(chunk)
        if len(data)>MAX_BYTES:
            raise ValueError("Attachment too large")
    return bytes(data)


@frappe.whitelist(methods=["GET"])
def download(merchant,recipient,event_key):
    if not _enabled("merchant_whatsapp_chat_enabled") or not _enabled("merchant_whatsapp_media_enabled"):
        frappe.throw("Attachments disabled")
    merchant,recipient,phone_id=_context(merchant,recipient)
    db=open_store(frappe.get_site_path("private"))
    try:
        event=read_event(db,event_key,phone_id)
        if event.get("merchant")!=merchant or event.get("sender")!=recipient:
            frappe.throw("Attachment unavailable",frappe.PermissionError)
        media=event.get("media") or {}
        media_id=media.get("id")
        if not isinstance(media_id,str) or not re.fullmatch(r"[0-9]{1,40}",media_id):
            frappe.throw("Attachment unavailable")
    finally:
        db.close()
    version,headers=_credentials()
    try:
        r=requests.get(f"https://graph.facebook.com/{version}/{media_id}",params={"phone_number_id":phone_id},
            headers=headers,timeout=(5,15),allow_redirects=False)
        if r.status_code!=200:
            raise ValueError("Provider unavailable")
        meta=r.json()
        mime=str(meta.get("mime_type") or "").split(";")[0].lower()
        url=meta.get("url")
        if mime not in TYPES or not valid_url(url) or not 0<int(meta.get("file_size",0))<=MAX_BYTES:
            raise ValueError("Attachment type or size unsupported")
        with requests.get(url,headers=headers,timeout=(5,20),stream=True,allow_redirects=False) as result:
            if result.status_code!=200:
                raise ValueError("Provider unavailable")
            data=_read_bounded(result)
        if not valid_content(data,mime):
            raise ValueError("Attachment format mismatch")
        expected=meta.get("sha256")
        if expected:
            import base64
            digest=hashlib.sha256(data).digest()
            if expected not in (digest.hex(),base64.b64encode(digest).decode()):
                raise ValueError("Attachment checksum mismatch")
        scan(data)
    except (requests.RequestException,ValueError,TypeError,KeyError):
        frappe.throw("Attachment unavailable or failed security checks")
    return Response(data,content_type="application/octet-stream",headers={
        "Content-Disposition":"attachment; filename=whatsapp"+TYPES[mime][1],
        "X-Content-Type-Options":"nosniff","Cache-Control":"private, no-store"})


@frappe.whitelist(methods=["POST"])
def send(merchant,recipient,request_id,voice_note=0):
    if not all(_enabled("merchant_whatsapp_"+key+"_enabled") for key in ("chat","send","media")):
        frappe.throw("Attachment sending disabled")
    merchant,recipient,phone_id=_context(merchant,recipient,write=True)
    file=frappe.request.files.get("file")
    if not file:
        frappe.throw("Attachment required")
    mime=str(file.mimetype or "").split(";")[0].lower()
    data=file.stream.read(MAX_BYTES+1)
    from .voice import normalize_recording
    voice_note=str(voice_note)=="1"
    if voice_note:
        if not _enabled("merchant_whatsapp_recording_enabled"):
            frappe.throw("Voice recording disabled")
        try:
            data=normalize_recording(data,mime,scan)
            mime="audio/ogg"
        except ValueError:
            frappe.throw("Voice recording could not be processed securely")
    if not valid_content(data,mime):
        frappe.throw("Unsupported attachment format or size")
    scan(data)
    version,headers=_credentials()
    db=open_store(frappe.get_site_path("private"))
    try:
        now=int(time.time())
        if opted_out(db,merchant,phone_id,recipient) or not window_open(db,merchant,phone_id,recipient,now):
            frappe.throw("WhatsApp sending is not permitted for this recipient")
        kind,ext=TYPES[mime]
        description="["+("voice note" if voice_note else kind+" attachment")+"; "+hashlib.sha256(data).hexdigest()[:16]+"]"
        new,state=claim_send(db,request_id,merchant,phone_id,recipient,frappe.session.user,description,now)
        if not new:
            return {"status":state,"duplicate":True}
        state="uncertain"
        provider_id=None
        try:
            uploaded=requests.post(f"https://graph.facebook.com/{version}/{phone_id}/media",headers=headers,
                data={"messaging_product":"whatsapp","type":mime},files={"file":("attachment"+ext,data,mime)},
                timeout=(5,30),allow_redirects=False)
            if uploaded.status_code!=200:
                state="rejected" if 400<=uploaded.status_code<500 else "uncertain"
            else:
                media_id=uploaded.json().get("id")
                if not isinstance(media_id,str) or not re.fullmatch(r"[0-9]{1,40}",media_id):
                    raise ValueError("Invalid media ID")
                item={"id":media_id}
                if kind=="document":
                    item["filename"]="attachment"+ext
                response=requests.post(f"https://graph.facebook.com/{version}/{phone_id}/messages",headers=headers,
                    json={"messaging_product":"whatsapp","recipient_type":"individual","to":recipient,"type":kind,kind:item},
                    timeout=(5,20),allow_redirects=False)
                if 200<=response.status_code<300:
                    candidate=response.json()["messages"][0]["id"]
                    if isinstance(candidate,str) and 0<len(candidate)<=512:
                        provider_id=candidate
                        state="accepted"
                elif response.status_code in (400,401,403,404,422):
                    state="rejected"
        except (requests.RequestException,ValueError,TypeError,KeyError,IndexError):
            state="uncertain"
        finish_send(db,request_id,state,provider_id)
        return {"status":state,"duplicate":False}
    finally:
        db.close()
