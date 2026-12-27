"""Desk-only Twilio configuration. Private files retain existing runtime format.
No live activation, outbound messages or provider mutations from these endpoints.
"""
import json
import os
import re
import stat
import tempfile
import frappe
from .twilio_provider import config_dir, load_config, valid_config, verify, NUMBER

def require_manager():
    if frappe.session.user == "Guest" or not ("System Manager" in frappe.get_roles() or frappe.session.user == "Administrator"):
        frappe.throw("System Manager required", frappe.PermissionError)

def folder(create=False):
    return config_dir(frappe.get_site_path("private"), create=create)

def read_private(name):
    try:
        fd = os.open(folder() / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd) as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077 or info.st_size > 65536:
                raise ValueError("Unsafe private configuration")
            data = json.load(stream)
            if not isinstance(data, dict):
                raise ValueError("Invalid private configuration")
            return data
    except FileNotFoundError:
        return {}

def write_private(name, data):
    directory = folder(create=True)
    fd, temp = tempfile.mkstemp(prefix=".settings-", dir=directory)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, directory / name)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def base_url():
    from frappe.utils import get_url
    from .voice_security import valid_base
    base = get_url().rstrip("/")
    if not valid_base(base):
        frappe.throw("Configure the site HTTPS public URL first.")
    return base

@frappe.whitelist(methods=["POST"])
def status():
    require_manager()
    p = load_config(frappe.get_site_path("private"))
    v = read_private("voice.json")
    w = read_private("whatsapp.json")
    # Never return credentials or a raw configuration object.
    return {"account_configured": bool(p), "business_number": p.get("business_number",""),
        "voice_configured": bool(v), "voice_enabled": v.get("enabled") is True,
        "live_calls": v.get("live_calls") is True, "whatsapp_configured": bool(w),
        "whatsapp_number": w.get("number",""), "whatsapp_transport": "not_implemented",
        "incoming_url": base_url()+"/api/method/abenext_merchant.support.voice_webhooks.incoming",
        "outgoing_url": base_url()+"/api/method/abenext_merchant.support.voice_webhooks.outgoing"}

@frappe.whitelist(methods=["POST"])
def save_account(account_sid, auth_token, phone_number_sid, business_number):
    require_manager()
    candidate = dict(account_sid=account_sid, auth_token=auth_token,
        phone_number_sid=phone_number_sid, business_number=business_number)
    if not valid_config(candidate) or not phone_number_sid or not business_number:
        frappe.throw("Invalid Twilio account or number details.")
    with frappe.cache().lock("abenext-twilio-config", timeout=120, blocking_timeout=5):
        if read_private("voice.json").get("enabled") is True:
            frappe.throw("Disable voice before replacing provider credentials.")
        result = verify(candidate)
        if not result.get("voice_capable"):
            frappe.throw("Account or voice number verification failed.")
        write_private("config.json", candidate)
    return {"saved": True, "voice_capable": True}

@frappe.whitelist(methods=["POST"])
def save_voice(api_key_sid, api_key_secret, application_sid, agent_user, test_destination, incoming=1, outgoing=1):
    require_manager()
    if not re.fullmatch(r"SK[0-9a-fA-F]{32}", api_key_sid or "") or not re.fullmatch(r"AP[0-9a-fA-F]{32}", application_sid or "") or not api_key_secret or len(api_key_secret)>256:
        frappe.throw("Invalid voice credentials.")
    if agent_user == "Guest" or not frappe.db.get_value("User", agent_user, "enabled"):
        frappe.throw("Select an enabled agent.")
    if not NUMBER.fullmatch(test_destination or ""):
        frappe.throw("Enter an explicit test number in international format.")
    with frappe.cache().lock("abenext-twilio-config", timeout=120, blocking_timeout=5):
        p = load_config(frappe.get_site_path("private"))
        if not verify(p).get("voice_capable"):
            frappe.throw("Verify Twilio account first.")
        old = read_private("voice.json")
        if old.get("enabled") is True:
            frappe.throw("Disable voice before editing credentials.")
        from twilio.rest import Client
        from twilio.http.http_client import TwilioHttpClient
        try:
            client = Client(api_key_sid, api_key_secret, account_sid=p["account_sid"],
                http_client=TwilioHttpClient(timeout=15))
            app = client.applications(application_sid).fetch()
            if app.account_sid != p["account_sid"] or app.sid != application_sid:
                raise ValueError("Application mismatch")
        except Exception:
            frappe.throw("Voice API key or TwiML application verification failed.")
        # Retain other assigned agents; reset activation and test allowlist explicitly.
        agents = dict(old.get("agents", {}))
        agents[agent_user] = {"enabled": True, "incoming": str(incoming)=="1", "outgoing": str(outgoing)=="1", "numbers":[p["business_number"]]}
        old.update(dict(enabled=False, live_calls=False, api_key_sid=api_key_sid,
            api_key_secret=api_key_secret, application_sid=application_sid,
            public_base_url=base_url(), agents=agents, test_destinations=[test_destination],
            conference_incoming_enabled=False, queue_dispatch_enabled=False, conference_outgoing_enabled=False))
        write_private("voice.json", old)
    return {"saved":True, "enabled":False, "live_calls":False}

@frappe.whitelist(methods=["POST"])
def disable_voice():
    require_manager()
    with frappe.cache().lock("abenext-twilio-config", timeout=120, blocking_timeout=5):
        v=read_private("voice.json")
        if v:
            v.update(enabled=False,live_calls=False)
            write_private("voice.json",v)
    return {"enabled":False}

@frappe.whitelist(methods=["POST"])
def enable_test_voice():
    require_manager()
    with frappe.cache().lock("abenext-twilio-config", timeout=120, blocking_timeout=5):
        v=read_private("voice.json")
        p=load_config(frappe.get_site_path("private"))
        if not v.get("test_destinations") or not v.get("agents") or not verify(p).get("voice_capable"):
            frappe.throw("Complete verified voice configuration first.")
        if v.get("live_calls") is True:
            frappe.throw("Disable live voice before switching to test mode.")
        # Existing configs must pass the same credential and callback checks.
        from twilio.rest import Client
        from twilio.http.http_client import TwilioHttpClient
        base=base_url()
        try:
            client=Client(v["api_key_sid"],v["api_key_secret"],account_sid=p["account_sid"],
                http_client=TwilioHttpClient(timeout=15))
            app=client.applications(v["application_sid"]).fetch()
            if app.account_sid!=p["account_sid"] or app.voice_url!=base+"/api/method/abenext_merchant.support.voice_webhooks.outgoing" or app.voice_method!="POST":
                raise ValueError("Outgoing callback mismatch")
            number=Client(p["account_sid"],p["auth_token"],http_client=TwilioHttpClient(timeout=15)).incoming_phone_numbers(p["phone_number_sid"]).fetch()
            if number.voice_url!=base+"/api/method/abenext_merchant.support.voice_webhooks.incoming" or number.voice_method!="POST" or number.voice_application_sid:
                raise ValueError("Incoming callback mismatch")
        except Exception:
            frappe.throw("Verify TwiML application and phone number POST webhook URLs in Twilio first.")
        if any(not NUMBER.fullmatch(n) for n in v["test_destinations"]):
            frappe.throw("Invalid test allowlist.")
        v.update(enabled=True,live_calls=False,public_base_url=base,conference_incoming_enabled=False,queue_dispatch_enabled=False,conference_outgoing_enabled=False)
        write_private("voice.json",v)
    return {"enabled":True,"live_calls":False}

@frappe.whitelist(methods=["POST"])
def save_whatsapp(number, messaging_service_sid=""):
    require_manager()
    if not NUMBER.fullmatch(number or "") or (messaging_service_sid and not re.fullmatch(r"MG[0-9a-fA-F]{32}", messaging_service_sid)):
        frappe.throw("Invalid WhatsApp number or Messaging Service SID.")
    with frappe.cache().lock("abenext-twilio-config", timeout=120, blocking_timeout=5):
        if not load_config(frappe.get_site_path("private")):
            frappe.throw("Configure Twilio account first.")
        write_private("whatsapp.json",dict(number=number,messaging_service_sid=messaging_service_sid,enabled=False))
    return {"saved":True,"enabled":False,"transport":"not_implemented"}
