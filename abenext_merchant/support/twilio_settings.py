"""Desk-only Twilio configuration. Private files retain existing runtime format.
Live calling requires explicit manager activation and fresh provider checks. No calls or messages are initiated by configuration endpoints.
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
        "account_sid":p.get("account_sid",""),"phone_number_sid":p.get("phone_number_sid",""),
        "api_key_sid":v.get("api_key_sid",""),"application_sid":v.get("application_sid",""),
        "test_destination":next(iter(v.get("test_destinations",[])),""),
        "messaging_service_sid":w.get("messaging_service_sid",""),
        "voice_configured": bool(v), "voice_enabled": v.get("enabled") is True,
        "live_calls": v.get("live_calls") is True, "whatsapp_configured": bool(w),
        "whatsapp_number": w.get("number",""), "whatsapp_sender_sid": w.get("sender_sid",""), "whatsapp_test_user": w.get("test_user",""), "whatsapp_test_recipient": w.get("test_recipient",""), "whatsapp_transport": "not_implemented",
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
def save_voice(api_key_sid, api_key_secret, application_sid, test_destination, agent_user=None, incoming=1, outgoing=1):
    require_manager()
    if not re.fullmatch(r"SK[0-9a-fA-F]{32}", api_key_sid or "") or not re.fullmatch(r"AP[0-9a-fA-F]{32}", application_sid or "") or not api_key_secret or len(api_key_secret)>256:
        frappe.throw("Invalid voice credentials.")
    if agent_user and (agent_user == "Guest" or not frappe.db.get_value("User", agent_user, "enabled")):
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
        if agent_user:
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
    return _enable_voice(live=False)

@frappe.whitelist(methods=["POST"])
def enable_live_voice(confirm=None):
    require_manager()
    if confirm != "ENABLE LIVE CALLING":
        frappe.throw("Explicit live calling confirmation required.")
    return _enable_voice(live=True)

def _enable_voice(live=False):
    with frappe.cache().lock("abenext-twilio-config", timeout=120, blocking_timeout=5):
        v=read_private("voice.json")
        p=load_config(frappe.get_site_path("private"))
        if not v.get("test_destinations") or not any(a.get("enabled") is True and a.get("numbers") and (a.get("incoming") or a.get("outgoing")) for a in v.get("agents",{}).values()) or not verify(p).get("voice_capable"):
            frappe.throw("Complete verified voice configuration first.")
        if not live and v.get("live_calls") is True:
            frappe.throw("Disable live voice before switching to test mode.")
        if live and v.get("enabled") is not True:
            frappe.throw("Enable and verify test calling before live activation.")
        if live and any(v.get(k) is True for k in ("conference_incoming_enabled","queue_dispatch_enabled","conference_outgoing_enabled")):
            frappe.throw("Live activation currently supports direct calls only. Review conference configuration first.")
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
            provider_client=Client(p["account_sid"],p["auth_token"],http_client=TwilioHttpClient(timeout=15))
            if live:
                account=provider_client.api.accounts(p["account_sid"]).fetch()
                if account.sid!=p["account_sid"] or account.status!="active" or account.type!="Full":
                    raise ValueError("Full active Twilio account required")
            candidates=dict(v.get("business_numbers",{}))
            candidates[p["business_number"]]=p["phone_number_sid"]
            assigned={n for a in v.get("agents",{}).values() if a.get("enabled") is True for n in a.get("numbers",[])}
            for n in assigned:
                number=provider_client.incoming_phone_numbers(candidates[n]).fetch()
                if number.account_sid!=p["account_sid"] or number.phone_number!=n or not number.capabilities.get("voice") or number.voice_url!=base+"/api/method/abenext_merchant.support.voice_webhooks.incoming" or number.voice_method!="POST" or number.voice_application_sid:
                    raise ValueError("Incoming callback mismatch")
        except Exception:
            frappe.throw("Verify active Twilio account, credentials and both POST webhook URLs first. Live mode requires a full (non-trial) account.")
        if any(not NUMBER.fullmatch(n) for n in v["test_destinations"]):
            frappe.throw("Invalid test allowlist.")
        v.update(enabled=True,live_calls=live,public_base_url=base,conference_incoming_enabled=False,queue_dispatch_enabled=False,conference_outgoing_enabled=False)
        write_private("voice.json",v)
    return {"enabled":True,"live_calls":live}

@frappe.whitelist(methods=["POST"])
def save_whatsapp(number, messaging_service_sid="", sender_sid="", test_user="", test_recipient=""):
    require_manager()
    if not NUMBER.fullmatch(number or "") or (messaging_service_sid and not re.fullmatch(r"MG[0-9a-fA-F]{32}", messaging_service_sid)):
        frappe.throw("Invalid WhatsApp number or Messaging Service SID.")
    if any(frappe.conf.get(k) in (1,"1",True) for k in ("merchant_twilio_whatsapp_chat_pilot_enabled","merchant_twilio_whatsapp_voice_pilot_enabled")):
        frappe.throw("Disable chat and voice pilots before editing sender settings.")
    if bool(test_user) != bool(test_recipient):
        frappe.throw("Select both test user and recipient, or leave both blank.")
    if test_user and (test_user=="Guest" or not NUMBER.fullmatch(test_recipient) or test_recipient==number or not frappe.db.exists("User",{"name":test_user,"enabled":1,"user_type":"System User"})):
        frappe.throw("Invalid pilot user or recipient.")
    from .twilio_whatsapp_sender import inspect, SENDER
    if not SENDER.fullmatch(sender_sid or ""):
        frappe.throw("Enter the registered WhatsApp Sender SID (XE...).")
    with frappe.cache().lock("abenext-twilio-config", timeout=120, blocking_timeout=5):
        provider = load_config(frappe.get_site_path("private"))
        result = inspect(provider, number, sender_sid)
        if not result["verified"]:
            frappe.throw("WhatsApp sender verification failed: " + result["status"])
        old=read_private("whatsapp.json")
        if old.get("number")!=number or old.get("sender_sid")!=sender_sid:
            old={}
        old.update(number=number,sender_sid=sender_sid,messaging_service_sid=messaging_service_sid,test_user=test_user,test_recipient=test_recipient,enabled=False)
        write_private("whatsapp.json",old)
    return {"saved":True,"enabled":False,"transport":"not_implemented",**result}

@frappe.whitelist(methods=["POST"])
def whatsapp_sender_status():
    require_manager()
    from .twilio_whatsapp_sender import inspect
    w = read_private("whatsapp.json")
    result = inspect(load_config(frappe.get_site_path("private")), w.get("number"), w.get("sender_sid"))
    return {**result, "transport":"not_implemented", "enabled":False}


def assignment_snapshot(v,p):
    numbers=dict(v.get("business_numbers",{}))
    if p.get("business_number"):
        numbers[p["business_number"]]=p["phone_number_sid"]
    return {"numbers":[{"number":n,"phone_sid":sid,"primary":n==p.get("business_number")} for n,sid in sorted(numbers.items())],
        "agents":[{"user":u,"enabled":a.get("enabled") is True,"incoming":a.get("incoming") is True,"outgoing":a.get("outgoing") is True,"numbers":a.get("numbers",[])} for u,a in sorted(v.get("agents",{}).items())],
        "voice_enabled":v.get("enabled") is True,"voice_configured":bool(v.get("api_key_sid"))}

@frappe.whitelist(methods=["POST"])
def assignments():
    require_manager()
    result = assignment_snapshot(read_private("voice.json"),load_config(frappe.get_site_path("private")))
    for agent in result["agents"]:
        row = frappe.db.get_value("User", agent["user"], ["full_name", "enabled"], as_dict=True)
        agent["full_name"] = row.full_name if row else ""
        agent["user_exists"] = bool(row)
        agent["user_enabled"] = bool(row and row.enabled)
    return result

def editable_config(agent_only=False):
    v=read_private("voice.json")
    p=load_config(frappe.get_site_path("private"))
    if not p or not v.get("api_key_sid"):
        frappe.throw("Configure account and calling credentials first.")
    if not agent_only and (v.get("enabled") is True or v.get("live_calls") is True):
        frappe.throw("Disable calling and finish active calls before editing numbers.")
    return v,p

@frappe.whitelist(methods=["POST"])
def save_number(number,phone_sid):
    require_manager()
    if not NUMBER.fullmatch(number or "") or not re.fullmatch(r"PN[0-9a-fA-F]{32}",phone_sid or ""):
        frappe.throw("Invalid calling number or SID.")
    with frappe.cache().lock("abenext-twilio-config",timeout=120,blocking_timeout=5):
        v,p=editable_config()
        if number==p["business_number"] and phone_sid!=p["phone_number_sid"]:
            frappe.throw("Primary number belongs to Account & Number settings.")
        if not verify(dict(p,business_number=number,phone_number_sid=phone_sid)).get("voice_capable"):
            frappe.throw("Number ownership or voice capability verification failed.")
        numbers=dict(v.get("business_numbers",{}))
        if number!=p["business_number"]:
            numbers[number]=phone_sid
        v["business_numbers"]=numbers
        write_private("voice.json",v)
        return assignment_snapshot(v,p)

@frappe.whitelist(methods=["POST"])
def remove_number(number):
    require_manager()
    with frappe.cache().lock("abenext-twilio-config",timeout=120,blocking_timeout=5):
        v,p=editable_config()
        if number==p["business_number"] or any(number in a.get("numbers",[]) for a in v.get("agents",{}).values()):
            frappe.throw("Primary or assigned numbers cannot be removed.")
        v.setdefault("business_numbers",{}).pop(number,None)
        write_private("voice.json",v)
        return assignment_snapshot(v,p)

def require_idle_agent(user, provider, config):
    """Caller holds the agent presence lock. Fail closed on provider lookup errors."""
    import time
    from .voice_presence import load, durable_counts
    w = read_private("whatsapp.json")
    selected = w.get("voice_test_agents") or ([w["test_user"]] if w.get("test_user") else [])
    if user in selected:
        snapshot = whatsapp_voice_snapshot()
        if snapshot["voice_pilot_enabled"] or snapshot["active_slots"]:
            frappe.throw("Finish WhatsApp calls and disable the WhatsApp voice pilot before changing a selected WhatsApp agent.")
    from .voice_access import identity
    from .voice_provider_busy import check
    state = load(user, time.time())
    active, inviting = durable_counts(user)
    if state["devices"] or state["owner"] or active or inviting:
        frappe.throw("Close this agent's dialer on all devices and finish active calls before changing the assignment.")
    if config.get("enabled") is True or config.get("live_calls") is True:
        if check(provider, "client:" + identity(user), include_pending=True):
            frappe.throw("Agent has a pending call or Twilio call status cannot be verified. Retry when idle.")

def verify_live_agent_numbers(provider, config, numbers):
    if config.get("enabled") is not True:
        return
    from twilio.rest import Client
    from twilio.http.http_client import TwilioHttpClient
    candidates = dict(config.get("business_numbers", {}))
    candidates[provider["business_number"]] = provider["phone_number_sid"]
    expected = base_url() + "/api/method/abenext_merchant.support.voice_webhooks.incoming"
    try:
        client = Client(provider["account_sid"], provider["auth_token"], http_client=TwilioHttpClient(timeout=5))
        for n in numbers:
            row = client.incoming_phone_numbers(candidates[n]).fetch()
            if row.account_sid != provider["account_sid"] or row.phone_number != n or not row.capabilities.get("voice") or row.voice_url != expected or row.voice_method != "POST" or row.voice_application_sid:
                raise ValueError("Number webhook mismatch")
    except Exception:
        frappe.throw("Verify each assigned number's incoming POST webhook before changing live assignments.")

@frappe.whitelist(methods=["POST"])
def save_agent(user,numbers,enabled=1,incoming=1,outgoing=1):
    require_manager()
    if isinstance(numbers,str):
        numbers=frappe.parse_json(numbers)
    if not isinstance(numbers,list) or not numbers or len(numbers)>20 or any(not isinstance(n,str) or not NUMBER.fullmatch(n) for n in numbers):
        frappe.throw("Select valid assigned numbers.")
    if not isinstance(user,str) or user=="Guest" or not frappe.db.get_value("User",user,"enabled") or (user != "Administrator" and frappe.db.get_value("User",user,"user_type") != "System User"):
        frappe.throw("Select an enabled ERP System User.")
    from .voice_presence import lock
    with frappe.cache().lock("abenext-twilio-config",timeout=120,blocking_timeout=5):
        v,p=editable_config(agent_only=True)
        from .voice_numbers import verified_numbers
        if not set(numbers).issubset(verified_numbers(p,v)):
            frappe.throw("Assigned numbers must be verified.")
        agents=v.setdefault("agents",{})
        row=dict(agents.get(user,{}))
        row.update(enabled=str(enabled)=="1",incoming=str(incoming)=="1",outgoing=str(outgoing)=="1",numbers=sorted(set(numbers)))
        if row["enabled"] and not (row["incoming"] or row["outgoing"]):
            frappe.throw("Select at least one calling direction.")
        if row == agents.get(user):
            return assignment_snapshot(v,p)
        if row["enabled"]:
            verify_live_agent_numbers(p,v,row["numbers"])
        with lock(user):
            require_idle_agent(user,p,v)
            agents[user]=row
            write_private("voice.json",v)
        return assignment_snapshot(v,p)

@frappe.whitelist(methods=["POST"])
def remove_agent(user):
    require_manager()
    if not isinstance(user,str) or not user or len(user)>320 or user=="Guest":
        frappe.throw("Invalid agent.")
    from .voice_presence import lock
    with frappe.cache().lock("abenext-twilio-config",timeout=120,blocking_timeout=5):
        v,p=editable_config(agent_only=True)
        agents=v.setdefault("agents",{})
        if user not in agents:
            return assignment_snapshot(v,p)
        with lock(user):
            require_idle_agent(user,p,v)
            agents.pop(user,None)
            write_private("voice.json",v)
        return assignment_snapshot(v,p)


@frappe.whitelist(methods=["POST"])
def agent_live_status():
    """Manager-only read-only presence. No provider polling or call mutations."""
    require_manager()
    import time
    from .voice_presence import load, durable_counts
    from .voice_team_status import classify
    v = read_private("voice.json")
    now = time.time()
    rows = []
    for user, agent in sorted(v.get("agents", {}).items()):
        profile = frappe.db.get_value("User", user, ["full_name", "enabled"], as_dict=True) or {}
        enabled = bool(profile.get("enabled")) and agent.get("enabled") is True and v.get("enabled") is True
        state = load(user, now)
        active, inviting = durable_counts(user)
        status, count = classify(enabled, state, active, inviting)
        rows.append({"user": user, "name": profile.get("full_name") or user,
                     "status": status, "active_calls": count,
                     "devices": len(state["devices"]), "numbers": agent.get("numbers", []),
                     "incoming": agent.get("incoming") is True, "outgoing": agent.get("outgoing") is True})
    frappe.local.response.setdefault("headers", {})["Cache-Control"] = "no-store, private"
    return {"agents": rows}


def whatsapp_voice_snapshot():
    import time
    from .voice_presence import load,durable_counts
    from .voice_team_status import classify
    from . import twilio_whatsapp_store as store
    w=read_private("whatsapp.json")
    v=read_private("voice.json")
    provider=load_config(frappe.get_site_path("private"))
    users=w.get("voice_test_agents") or ([w["test_user"]] if w.get("test_user") else [])
    recipients=w.get("voice_test_recipients") or ([w["test_recipient"]] if w.get("test_recipient") else [])
    active=[]
    if provider and w.get("number") and (folder()/"whatsapp-chat-pilot.sqlite3").is_file():
        c=dict(provider,business_number=w["number"])
        with store.store(frappe.get_site_path("private")) as db:
            active=db.execute("""SELECT actor FROM calls WHERE scope=?
                AND state NOT IN ('completed','busy','failed','no-answer','canceled')""",(store.scope(c),)).fetchall()
    rows=[]
    now=time.time()
    for user,a in sorted(v.get("agents",{}).items()):
        profile=frappe.db.get_value("User",user,["full_name","enabled","user_type"],as_dict=True) or {}
        eligible=bool(profile.get("enabled")) and profile.get("user_type")=="System User" and a.get("enabled") is True and a.get("incoming") is True and w.get("number") in a.get("numbers",[])
        if not eligible and user not in users:
            continue
        state=load(user,now)
        calls,inviting=durable_counts(user)
        reserved=sum(1 for row in active if row[0]==user)
        status,_=classify(eligible and v.get("enabled") is True,state,max(calls,reserved),inviting)
        rows.append(dict(user=user,name=profile.get("full_name") or user,eligible=eligible,selected=user in users,status=status,whatsapp_slots=reserved,devices=len(state["devices"])))
    return dict(agents=rows,recipients=recipients,active_slots=len(active),limit=3,
        voice_pilot_enabled=frappe.conf.get("merchant_twilio_whatsapp_voice_pilot_enabled") in (1,"1",True),
        live_voice=frappe.conf.get("merchant_twilio_whatsapp_live_chat_enabled") in (1,"1",True) and frappe.conf.get("merchant_twilio_whatsapp_live_voice_enabled") in (1,"1",True),
        routing="first_available",sender_configured=bool(w.get("sender_sid")))

@frappe.whitelist(methods=["POST"])
def whatsapp_voice_assignments():
    require_manager()
    return whatsapp_voice_snapshot()

@frappe.whitelist(methods=["POST"])
def save_whatsapp_voice_assignments(users,recipients):
    require_manager()
    if isinstance(users,str):
        users=frappe.parse_json(users)
    if isinstance(recipients,str):
        recipients=frappe.parse_json(recipients)
    if not isinstance(users,list) or not 1<=len(users)<=10 or any(not isinstance(u,str) or not u or u=="Guest" for u in users):
        frappe.throw("Select 1 to 10 eligible incoming agents.")
    from .twilio_whatsapp_voice import live_enabled as live_voice_enabled
    minimum=0 if live_voice_enabled() else 1
    if not isinstance(recipients,list) or not minimum<=len(recipients)<=20 or any(not isinstance(n,str) or not NUMBER.fullmatch(n) for n in recipients):
        frappe.throw("Enter valid authorized caller numbers (optional in live voice mode).")
    with frappe.cache().lock("abenext-twilio-config",timeout=120,blocking_timeout=5):
        snapshot=whatsapp_voice_snapshot()
        if snapshot["voice_pilot_enabled"] or snapshot["active_slots"]:
            frappe.throw("Disable the WhatsApp voice pilot and finish active calls before editing.")
        if not snapshot["sender_configured"]:
            frappe.throw("Verify and save the WhatsApp sender first.")
        eligible={a["user"] for a in snapshot["agents"] if a["eligible"]}
        if not set(users).issubset(eligible):
            frappe.throw("Every selected agent must have an enabled incoming assignment for this number.")
        w=read_private("whatsapp.json")
        if w.get("number") in recipients:
            frappe.throw("The business number cannot be a test caller.")
        w.update(voice_test_agents=list(dict.fromkeys(users)),voice_test_recipients=list(dict.fromkeys(recipients)))
        write_private("whatsapp.json",w)
    return whatsapp_voice_snapshot()


WHATSAPP_FLAGS={
    "chat":"merchant_twilio_whatsapp_chat_pilot_enabled",
    "voice":"merchant_twilio_whatsapp_voice_pilot_enabled",
    "media":"merchant_twilio_whatsapp_media_enabled",
    "outgoing_media":"merchant_twilio_whatsapp_outgoing_media_enabled",
    "recording":"merchant_twilio_whatsapp_recording_enabled",
}

@frappe.whitelist(methods=["POST"])
def whatsapp_activation_status():
    require_manager()
    return {"flags":{k:frappe.conf.get(v) in (1,"1",True) for k,v in WHATSAPP_FLAGS.items()},
        "routing":"first_available","mode":"live_chat" if frappe.conf.get("merchant_twilio_whatsapp_live_chat_enabled") in (1,"1",True) else "authorized_test_only",
        "live_chat":frappe.conf.get("merchant_twilio_whatsapp_live_chat_enabled") in (1,"1",True),
        "live_voice":frappe.conf.get("merchant_twilio_whatsapp_live_chat_enabled") in (1,"1",True) and frappe.conf.get("merchant_twilio_whatsapp_live_voice_enabled") in (1,"1",True),
        "chat_webhook":base_url()+"/api/method/abenext_merchant.support.twilio_whatsapp_chat.message",
        "voice_webhook":base_url()+"/api/method/abenext_merchant.support.twilio_whatsapp_voice.incoming"}

@frappe.whitelist(methods=["POST"])
def save_whatsapp_activation(flags,confirm=None):
    """Persist manager preferences only; site flags remain deployment safety gates."""
    require_manager()
    if isinstance(flags,str):
        flags=frappe.parse_json(flags)
    if not isinstance(flags,dict) or set(flags)!=set(WHATSAPP_FLAGS) or any(type(v) is not bool for v in flags.values()):
        frappe.throw("Invalid WhatsApp feature selection.")
    if confirm!="SAVE TEST PREFERENCES":
        frappe.throw("Explicit test preference confirmation required.")
    if (flags["media"] and not flags["chat"]) or (flags["outgoing_media"] and not flags["media"]) or (flags["recording"] and not flags["outgoing_media"]):
        frappe.throw("Enable prerequisite features first.")
    with frappe.cache().lock("abenext-twilio-config",timeout=120,blocking_timeout=5):
        w=read_private("whatsapp.json")
        if not w.get("sender_sid"):
            frappe.throw("Save the verified WhatsApp sender first.")
        if any(flags.values()):
            from .twilio_whatsapp_sender import inspect
            provider=load_config(frappe.get_site_path("private"))
            check=inspect(provider,w.get("number"),w.get("sender_sid"))
            if not check["verified"]:
                frappe.throw("WhatsApp sender is not verified online.")
            if flags["voice"] and not check["voice_application_configured"]:
                frappe.throw("Configure the WhatsApp voice application at Twilio first.")
        w["requested_test_features"]=flags
        write_private("whatsapp.json",w)
    return {"saved":True,"requested":flags,"effective":whatsapp_activation_status()["flags"],
        "requires_deployment_review":True}

@frappe.whitelist(methods=["POST"])
def whatsapp_activation_preferences():
    require_manager()
    data=whatsapp_activation_status()
    data["requested"]=read_private("whatsapp.json").get("requested_test_features",{})
    return data
