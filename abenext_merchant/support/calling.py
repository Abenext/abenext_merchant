"""Read-only Meta call-permission lookup. No call or media session is initiated."""
import time
import re


def interpret(data,now=None):
    now=int(time.time()) if now is None else now
    if not isinstance(data,dict):
        return {"available":False,"permission":"unknown","provider_allows_call":False,"call_ready":False}
    permission=data.get("permission") or {}
    actions=data.get("actions") or []
    if not isinstance(permission,dict) or not isinstance(actions,list):
        return {"available":False,"permission":"unknown","provider_allows_call":False,"call_ready":False}
    status=permission.get("status")
    if status not in ("no_permission","temporary","permanent"):
        status="unknown"
    expiry=permission.get("expiration_time",permission.get("expiration"))
    valid=status=="permanent" or (status=="temporary" and isinstance(expiry,int) and expiry>now)
    action=any(isinstance(a,dict) and a.get("action_name")=="start_call" and
               a.get("can_perform_action") is True for a in actions)
    return {"available":True,"permission":status,"provider_allows_call":bool(valid and action),
            "call_ready":False}


def permission_status(merchant,recipient):
    import frappe
    import requests
    from .chat_api import _enabled,_context
    from .media_api import _credentials
    from .inbox import open_store
    from .chat_store import opted_out
    if not _enabled("merchant_whatsapp_calling_check_enabled") or not _enabled("merchant_whatsapp_chat_enabled"):
        return {"available":False,"permission":"unknown","provider_allows_call":False,"call_ready":False}
    merchant,recipient,phone_id=_context(merchant,recipient)
    db=open_store(frappe.get_site_path("private"))
    try:
        if opted_out(db,merchant,phone_id,recipient):
            return {"available":False,"permission":"opted_out","provider_allows_call":False,"call_ready":False}
    finally:
        db.close()
    version,headers=_credentials()
    try:
        response=requests.get(f"https://graph.facebook.com/{version}/{phone_id}/call_permissions",
            params={"user_wa_id":recipient},headers=headers,timeout=(5,15),allow_redirects=False)
        if response.status_code==200:
            return interpret(response.json())
    except (requests.RequestException,ValueError,TypeError,AttributeError):
        pass
    return {"available":False,"permission":"unknown","provider_allows_call":False,"call_ready":False}
