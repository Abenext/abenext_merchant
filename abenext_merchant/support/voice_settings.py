"""Operational settings only; credentials and live activation remain private."""
import frappe

DOCTYPE = "Abenext Call Center Settings"
LIMITS = {
    "queue_wait_seconds": (120,15,300),
    "ring_timeout_seconds": (25,5,60),
    "max_call_seconds": (600,60,14400),
    "heartbeat_seconds": (15,5,60),
    "presence_expiry_seconds": (45,15,180),
    "music_volume": (60,0,100),
    "ringtone_volume": (60,0,100),
    "voicemail_max_seconds": (120,10,600),
    "follow_up_due_days": (1,0,30),
    "review_timeout_minutes": (30,5,1440),
}
def install_schema():
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required",frappe.PermissionError)
    if frappe.db.exists("DocType",DOCTYPE):
        return
    frappe.get_doc({"doctype":"DocType","name":DOCTYPE,"module":"Abenext Merchant","custom":1,"issingle":1,
        "fields":schema(),"permissions":[{"role":"System Manager","read":1,"write":1}]}).insert()

def schema():
    fields = [{"fieldname":k,"label":k.replace("_"," ").title(),"fieldtype":"Int","default":str(v[0]),"reqd":1} for k,v in LIMITS.items()]
    fields += [{"fieldname":"routing_mode","label":"Routing Mode","fieldtype":"Select","options":"ring_all\nround_robin\nleast_busy\nmerchant_assigned","default":"ring_all","reqd":1}]
    fields += [
        {"fieldname":"recording_enabled","label":"Enable Call Recording","fieldtype":"Check","default":"0"},
        {"fieldname":"record_incoming","label":"Record Incoming Calls","fieldtype":"Check","default":"1"},
        {"fieldname":"record_outgoing","label":"Record Outgoing Calls","fieldtype":"Check","default":"1"},
        {"fieldname":"recording_consent_announcement","label":"Recording Consent Announcement","fieldtype":"Small Text","default":"To agree to call recording, press one. To continue without recording, press two."},
        {"fieldname":"auto_register_calling","label":"Automatically Register Calling","fieldtype":"Check","default":"1"},
        {"fieldname":"ringtone_file","label":"Incoming Ringtone MP3 (Public Audio)","fieldtype":"Attach"},
        {"fieldname":"ringtone_enabled","label":"Enable Incoming Ringtone","fieldtype":"Check","default":"1"},
        {"fieldname":"dialer_name","label":"Dialer Name","fieldtype":"Data","default":"Abenext Dialer","reqd":1},
        {"fieldname":"auto_unreviewed_task","label":"Auto Follow Up Task for Unreviewed Calls","fieldtype":"Check","default":"0"},
        {"fieldname":"auto_voicemail_task","label":"Auto Follow Up Task for Voicemail","fieldtype":"Check","default":"1"},
        {"fieldname":"auto_missed_call_task","label":"Auto Follow Up Task for Missed Call","fieldtype":"Check","default":"1"},
        {"fieldname":"follow_up_priority","label":"Automatic Follow Up Priority","fieldtype":"Select","options":"Low\nMedium\nHigh","default":"Medium","reqd":1},
        {"fieldname":"follow_up_reminders_enabled","label":"Daily Follow Up Reminders","fieldtype":"Check","default":"0"},
        {"fieldname":"follow_up_default_agent","label":"Default Follow Up Agent","fieldtype":"Link","options":"User"},
        {"fieldname":"voicemail_enabled","label":"Enable Voicemail","fieldtype":"Check","default":"0"},
        {"fieldname":"voicemail_consent_announcement","label":"Voicemail Consent Announcement","fieldtype":"Small Text","default":"To consent to recording and leave a voicemail, press one. Otherwise hang up."},
        {"fieldname":"queue_enabled","label":"Enable Call Queue","fieldtype":"Check","default":"1"},
        {"fieldname":"all_agents_busy_action","label":"When All Agents Busy","fieldtype":"Select","options":"Queue\nBusy Tone\nDisconnect","default":"Queue","reqd":1},
        {"fieldname":"queue_timeout_action","label":"Queue Timeout Action","fieldtype":"Select","options":"Announcement\nVoicemail\nDisconnect","default":"Announcement","reqd":1},
        {"fieldname":"queue_timeout_announcement","label":"Queue Timeout Announcement","fieldtype":"Small Text","default":"All agents are busy. Please call again later."}
    ]
    for kind in ("hold","transfer","queue"):
        fields += [{"fieldname":kind+"_music_enabled","label":kind.title()+" Music Enabled","fieldtype":"Check","default":"1"},
                   {"fieldname":kind+"_music_url","label":kind.title()+" Music URL","fieldtype":"Data","options":"URL"},
                   {"fieldname":kind+"_music_file","label":kind.title()+" MP3 (Public Audio)","fieldtype":"Attach"}]
    return organize_fields(fields)

def operational_settings():
    doc = frappe.get_single(DOCTYPE) if frappe.db.exists("DocType",DOCTYPE) else None
    result = {"dialer_name":str((doc.get("dialer_name") if doc else None) or "Abenext Dialer").strip()[:80] or "Abenext Dialer"}
    for key,(default,low,high) in LIMITS.items():
        value = doc.get(key) if doc else None
        result[key] = default if value is None else max(low,min(int(value),high))
    result["presence_expiry_seconds"] = max(result["presence_expiry_seconds"],result["heartbeat_seconds"]*2)
    mode = doc.get("routing_mode") if doc else None
    result["routing_mode"] = mode if mode in ("ring_all","round_robin","least_busy","merchant_assigned") else "ring_all"
    for kind in ("hold","transfer","queue"):
        result[kind+"_music_enabled"] = bool(doc.get(kind+"_music_enabled")) if doc else True
        result[kind+"_music_url"] = doc.get(kind+"_music_url") if doc else None
        if doc and doc.get(kind+"_music_file"):
            from urllib.parse import quote
            path = doc.get(kind+"_music_file")
            if path.startswith("/files/") and "/" not in path[len("/files/"):] and path.lower().endswith(".mp3"):
                exists = frappe.db.exists("File",{"file_url":path,"is_private":0,"attached_to_doctype":DOCTYPE,"attached_to_name":DOCTYPE})
                if exists:
                    from frappe.utils import get_url
                    result[kind+"_music_url"] = get_url().rstrip("/") + quote(path,safe="/")
    result["recording_enabled"]=bool(doc.get("recording_enabled")) if doc else False
    result["record_incoming"]=bool(doc.get("record_incoming")) if doc else True
    result["record_outgoing"]=bool(doc.get("record_outgoing")) if doc else True
    result["recording_consent_announcement"]=(doc.get("recording_consent_announcement") if doc else None) or "To agree to call recording, press one. To continue without recording, press two."
    result["auto_register_calling"]=bool(doc.get("auto_register_calling")) if doc else False
    result["ringtone_url"]=None
    path=doc.get("ringtone_file") if doc else None
    if path and path.startswith("/files/") and "/" not in path[7:] and path.lower().endswith(".mp3"):
        if frappe.db.exists("File",{"file_url":path,"is_private":0,"attached_to_doctype":DOCTYPE,"attached_to_name":DOCTYPE}):
            from urllib.parse import quote
            result["ringtone_url"]=quote(path,safe="/")
    result["ringtone_enabled"] = bool(doc.get("ringtone_enabled")) if doc else True
    result["queue_enabled"] = bool(doc.get("queue_enabled")) if doc else True
    busy = doc.get("all_agents_busy_action") if doc else "Queue"
    result["all_agents_busy_action"] = busy if busy in ("Queue","Busy Tone","Disconnect") else "Disconnect"
    if not result["queue_enabled"] and result["all_agents_busy_action"] == "Queue":
        result["all_agents_busy_action"] = "Busy Tone"
    timeout = doc.get("queue_timeout_action") if doc else "Announcement"
    result["queue_timeout_action"] = timeout if timeout in ("Announcement","Voicemail","Disconnect") else "Disconnect"
    result["queue_timeout_announcement"] = (doc.get("queue_timeout_announcement") if doc else None) or "All agents are busy. Please call again later."
    result["voicemail_enabled"] = bool(doc.get("voicemail_enabled")) if doc else False
    result["voicemail_consent_announcement"] = (doc.get("voicemail_consent_announcement") if doc else None) or "To consent to recording and leave a voicemail, press one. Otherwise hang up."
    result["auto_voicemail_task"] = bool(doc.get("auto_voicemail_task")) if doc else True
    result["auto_missed_call_task"] = bool(doc.get("auto_missed_call_task")) if doc else True
    result["follow_up_default_agent"] = doc.get("follow_up_default_agent") if doc else None
    priority = doc.get("follow_up_priority") if doc else None
    result["follow_up_priority"] = priority if priority in ("Low","Medium","High") else "Medium"
    result["follow_up_reminders_enabled"] = bool(doc.get("follow_up_reminders_enabled")) if doc else False
    result["auto_unreviewed_task"] = bool(doc.get("auto_unreviewed_task")) if doc else False
    return result

@frappe.whitelist()
def branding():
    from abenext_merchant.support.voice_access import agent_access
    agent_access()
    opts=operational_settings()
    return {k:opts[k] for k in ("dialer_name","ringtone_enabled","ringtone_volume","ringtone_url","auto_register_calling")}

def organize_fields(fields):
    groups=[
        ("branding","General & Branding",["dialer_name"]),
        ("calling","Calling Settings",["auto_register_calling","ring_timeout_seconds","max_call_seconds","heartbeat_seconds","presence_expiry_seconds"]),
        ("audio","Audio Settings",["ringtone_enabled","ringtone_volume","ringtone_file"]),
        ("routing","Agent & Routing",["routing_mode"]),
        ("music","Hold & Transfer",["music_volume","hold_music_enabled","hold_music_url","hold_music_file","transfer_music_enabled","transfer_music_url","transfer_music_file"]),
        ("queue","Queue Management",["queue_enabled","queue_wait_seconds","all_agents_busy_action","queue_timeout_action","queue_timeout_announcement","queue_music_enabled","queue_music_url","queue_music_file"]),
        ("recording","Call Recording",["recording_enabled","record_incoming","record_outgoing","recording_consent_announcement"]),
        ("voicemail","Voicemail",["voicemail_enabled","voicemail_max_seconds","voicemail_consent_announcement"]),
        ("followup","Follow Up & Notifications",["auto_voicemail_task","auto_missed_call_task","auto_unreviewed_task","review_timeout_minutes","follow_up_default_agent","follow_up_priority","follow_up_due_days","follow_up_reminders_enabled"])
    ]
    remaining={f["fieldname"]:f for f in fields if not f["fieldname"].startswith("voice_section_")}
    result=[]
    for key,label,names in groups:
        items=[remaining.pop(n) for n in names if n in remaining]
        if items:
            result.append({"fieldname":"voice_section_"+key,"label":label,"fieldtype":"Section Break"})
            result.extend(items)
    if remaining:
        result.append({"fieldname":"voice_section_other","label":"Other Settings","fieldtype":"Section Break"})
        result.extend(remaining.values())
    return result
