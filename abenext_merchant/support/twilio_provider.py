"""Read-only Twilio account and number verification. No live messaging or calls."""
import base64
import json
import os
from pathlib import Path
import re
import stat
from urllib.error import HTTPError
from urllib.request import Request,build_opener,HTTPRedirectHandler

SID=re.compile(r"AC[0-9a-fA-F]{32}")
PHONE_SID=re.compile(r"PN[0-9a-fA-F]{32}")
NUMBER=re.compile(r"\+[1-9][0-9]{7,14}")
TOKEN=re.compile(r"[0-9a-fA-F]{32}")


def valid_config(c):
    return (isinstance(c,dict) and isinstance(c.get("account_sid"),str)
            and SID.fullmatch(c["account_sid"]) is not None
            and isinstance(c.get("auth_token"),str)
            and TOKEN.fullmatch(c["auth_token"]) is not None
            and isinstance(c.get("phone_number_sid",""),str)
            and (not c.get("phone_number_sid") or PHONE_SID.fullmatch(c["phone_number_sid"]) is not None)
            and isinstance(c.get("business_number",""),str)
            and (not c.get("business_number") or NUMBER.fullmatch(c["business_number"]) is not None))


def config_dir(private,create=False):
    p=Path(private)
    if not p.is_dir() or p.is_symlink():
        raise ValueError("Invalid private site directory")
    folder=p/"merchant-twilio"
    if create:
        folder.mkdir(mode=0o700,exist_ok=True)
    info=folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077:
        raise ValueError("Unsafe Twilio credential directory")
    return folder


def load_config(private):
    try:
        folder=config_dir(private)
        fd=os.open(folder/"config.json",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"r") as stream:
            info=os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077 or info.st_size>4096:
                raise ValueError("Unsafe credential file")
            c=json.load(stream)
        if not valid_config(c):
            raise ValueError("Invalid Twilio credentials")
        return c
    except FileNotFoundError:
        return {}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def get_json(path,c):
    # Callers construct paths solely from validated SIDs.
    url="https://api.twilio.com/2010-04-01/Accounts/"+path+".json"
    auth=base64.b64encode((c["account_sid"]+":"+c["auth_token"]).encode()).decode()
    req=Request(url,headers={"Authorization":"Basic "+auth,"Accept":"application/json"},method="GET")
    with build_opener(NoRedirect()).open(req,timeout=12) as r:
        body=r.read(262145)
        if len(body)>262144:
            raise ValueError("Provider response too large")
        data=json.loads(body)
        if not isinstance(data,dict):
            raise ValueError("Invalid provider response")
        return data


def verify(c,fetch=get_json):
    result={"configured":bool(valid_config(c)),"account_verified":False,
        "account_active":False,"number_configured":False,"number_verified":False,
        "voice_capable":False,"sms_capable":False,"whatsapp_verified":False,
        "live_enabled":False}
    if not result["configured"]:
        return result
    result["number_configured"]=bool(c.get("phone_number_sid") and c.get("business_number"))
    try:
        account=fetch(c["account_sid"],c)
        result["account_verified"]=account.get("sid")==c["account_sid"]
        result["account_active"]=result["account_verified"] and account.get("status")=="active"
        if not result["account_active"] or not result["number_configured"]:
            return result
        number=fetch(c["account_sid"]+"/IncomingPhoneNumbers/"+c["phone_number_sid"],c)
        result["number_verified"]=(number.get("sid")==c["phone_number_sid"] and
            number.get("account_sid")==c["account_sid"] and
            number.get("phone_number")==c["business_number"])
        caps=number.get("capabilities") or {}
        if result["number_verified"] and isinstance(caps,dict):
            result["voice_capable"]=caps.get("voice") is True
            result["sms_capable"]=caps.get("sms") is True
    except HTTPError as e:
        result["error"]="authentication_or_permission" if e.code in (401,403) else "provider_http_error"
    except Exception:
        result["error"]="provider_unavailable_or_invalid_response"
    return result


def status():
    import frappe
    if frappe.session.user!="Administrator":
        raise PermissionError("Administrator required")
    try:
        return verify(load_config(frappe.get_site_path("private")))
    except (OSError,ValueError,TypeError):
        return {"configured":False,"live_enabled":False,"error":"credential_file_unavailable_or_unsafe"}
