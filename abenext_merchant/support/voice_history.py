"""Internal call history primitives; migration and signed callback wiring required."""
import re
import frappe

DOCTYPE = "Abenext Voice Call"

def schema():
    return [
        {"fieldname":"call_sid","label":"Call SID","fieldtype":"Data","reqd":1,"unique":1},
        {"fieldname":"agent","label":"Agent","fieldtype":"Link","options":"User"},
        {"fieldname":"master_data","label":"Master Data","fieldtype":"Link","options":"Master Data"},
        {"fieldname":"direction","label":"Direction","fieldtype":"Select","options":"Incoming\nOutgoing"},
        {"fieldname":"customer_number","label":"Customer Number","fieldtype":"Data"},
        {"fieldname":"business_number","label":"Business Number","fieldtype":"Data"},
        {"fieldname":"call_status","label":"Call Status","fieldtype":"Data"},
        {"fieldname":"started_at","label":"Started At","fieldtype":"Datetime"},
        {"fieldname":"duration_seconds","label":"Duration (Seconds)","fieldtype":"Int"},
        {"fieldname":"recording_sid","label":"Recording SID","fieldtype":"Data"},
        {"fieldname":"recording_consent","label":"Recording Consent","fieldtype":"Check"},
        {"fieldname":"review_status","label":"Review Status","fieldtype":"Select","options":"Pending\nReviewed","default":"Pending"},
        {"fieldname":"reviewed_at","label":"Reviewed At","fieldtype":"Datetime"},
        {"fieldname":"recording_status","label":"Recording Status","fieldtype":"Data"},
    ]

def install_schema():
    """Explicit administrator migration; never invoked from a guest callback."""
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required", frappe.PermissionError)
    if frappe.db.exists("DocType", DOCTYPE):
        return
    frappe.get_doc({"doctype":"DocType","name":DOCTYPE,"module":"Abenext Merchant",
        "custom":1,"autoname":"field:call_sid","fields":schema(),
        "permissions":[{"role":"System Manager","read":1,"report":1}]}).insert()

@frappe.whitelist()
def my_history(limit=50):
    user = frappe.session.user
    if user == "Guest":
        frappe.throw("Login required", frappe.PermissionError)
    from abenext_merchant.support.voice_access import agent_access
    _,_,_,numbers=agent_access()
    rows = frappe.get_all(DOCTYPE, filters={"agent":user,"business_number":["in",numbers]}, fields=[
        "call_sid","master_data","direction","customer_number","business_number",
        "call_status","started_at","duration_seconds","recording_status","review_status","reviewed_at"],
        order_by="started_at desc", limit_page_length=max(1,min(int(limit),100)))
    return [row for row in rows if not row.master_data or frappe.has_permission("Master Data", "read", doc=row.master_data)]

def attach_recording(call_sid, recording_sid, status):
    """Internal only: invoke after validating provider signature and call ownership."""
    if not re.fullmatch(r"CA[0-9a-fA-F]{32}",call_sid or "") or not re.fullmatch(r"RE[0-9a-fA-F]{32}",recording_sid or ""):
        raise ValueError("Invalid provider identifier")
    if status not in ("completed","absent","failed","in-progress"):
        raise ValueError("Invalid recording status")
    doc = frappe.get_doc(DOCTYPE,call_sid)
    if not doc.recording_consent:
        raise ValueError("Recording consent missing")
    if doc.recording_sid and doc.recording_sid != recording_sid:
        raise ValueError("Recording mismatch")
    if doc.recording_status == "completed":
        return
    doc.recording_sid = recording_sid
    doc.recording_status = status
    doc.save(ignore_permissions=True)

@frappe.whitelist(methods=["POST"])
def mark_reviewed(call_sid):
    from abenext_merchant.support.voice_access import agent_access
    from abenext_merchant.support.voice_conference import sid
    provider,cfg,agent,numbers=agent_access()
    root=sid(call_sid,"CA")
    with frappe.cache().lock("aripay-review-"+root,timeout=60,blocking_timeout=5):
        row=frappe.db.get_value(DOCTYPE,root,["agent","business_number","master_data","call_status"],as_dict=True)
        if not row or row.agent!=frappe.session.user or row.business_number not in numbers:
            frappe.throw("Call unavailable",frappe.PermissionError)
        if row.master_data:
            frappe.get_doc("Master Data",row.master_data).check_permission("read")
        if row.call_status!="completed":
            frappe.throw("Only completed calls can be reviewed")
        frappe.db.set_value(DOCTYPE,root,{"review_status":"Reviewed","reviewed_at":frappe.utils.now_datetime()})
        frappe.db.commit()
        return {"status":"Reviewed"}

@frappe.whitelist()
def audio(call_sid):
    from abenext_merchant.support.voice_access import agent_access
    from abenext_merchant.support.voice_conference import sid
    from twilio.rest import Client
    from werkzeug.wrappers import Response
    import requests
    provider,cfg,agent,numbers=agent_access()
    root=sid(call_sid,"CA")
    row=frappe.get_doc(DOCTYPE,root)
    if row.agent!=frappe.session.user or row.business_number not in numbers or not row.recording_consent or row.recording_status!="completed":
        frappe.throw("Recording unavailable",frappe.PermissionError)
    if row.master_data:
        frappe.get_doc("Master Data",row.master_data).check_permission("read")
    rec=sid(row.recording_sid,"RE")
    account=sid(provider["account_sid"],"AC")
    recording=Client(account,provider["auth_token"]).recordings(rec).fetch()
    if recording.account_sid!=account or recording.status!="completed":
        frappe.throw("Recording mismatch",frappe.PermissionError)
    if getattr(recording,"conference_sid",None):
        from abenext_merchant.support.voice_session import DOCTYPE as SESSION
        conference_sid=frappe.db.get_value(SESSION,root,"conference_sid")
        if not conference_sid or recording.conference_sid!=conference_sid:
            frappe.throw("Recording conference mismatch",frappe.PermissionError)
        conference=Client(account,provider["auth_token"]).conferences(sid(conference_sid,"CF")).fetch()
        if conference.account_sid!=account or conference.friendly_name!="aripay-"+root:
            frappe.throw("Recording conference mismatch",frappe.PermissionError)
    elif recording.call_sid!=root:
        frappe.throw("Recording mismatch",frappe.PermissionError)
    url="https://api.twilio.com/2010-04-01/Accounts/"+account+"/Recordings/"+rec+".mp3"
    with requests.get(url,auth=(account,provider["auth_token"]),stream=True,timeout=(5,20),allow_redirects=False) as response:
        if response.status_code!=200 or not response.headers.get("Content-Type","").startswith("audio/"):
            frappe.throw("Recording unavailable")
        data=bytearray()
        for chunk in response.iter_content(65536):
            data.extend(chunk)
            if len(data)>20*1024*1024:
                frappe.throw("Recording too large")
    return Response(bytes(data),content_type="audio/mpeg",headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})


@frappe.whitelist(methods=["POST"])
def workspace_history(date_from=None,date_to=None):
    from .twilio_settings import require_manager
    from .voice_settings import operational_settings
    from frappe.utils import getdate, add_days
    require_manager()
    opts=operational_settings()
    filters=[]
    for value in (date_from,date_to):
        if value and not re.fullmatch(r"\d{4}-\d{2}-\d{2}",str(value)):
            frappe.throw("Invalid date")
    if date_from and date_to and getdate(date_from)>getdate(date_to):
        frappe.throw("From date must precede To date")
    if date_from:
        filters.append(["started_at",">=",str(getdate(date_from))+" 00:00:00"])
    if date_to:
        filters.append(["started_at","<",str(add_days(getdate(date_to),1))+" 00:00:00"])
    cap=1000
    rows=frappe.get_list(DOCTYPE,filters=filters,fields=["name","agent","master_data","direction","customer_number","call_status","started_at","duration_seconds","recording_status","recording_consent"],order_by="started_at desc, name desc",limit_page_length=cap+1)
    truncated=len(rows)>cap
    rows=rows[:cap]
    names=list({row.master_data for row in rows if row.master_data})
    merchants={}
    for i in range(0,len(names),100):
        for item in frappe.get_list("Master Data",filters={"name":["in",names[i:i+100]]},fields=["name","business_dba"],limit_page_length=100):
            merchants[item.name]=item.business_dba
    result=[]
    for row in rows:
        if row.master_data and row.master_data not in merchants:
            continue
        row["merchant"]=merchants.get(row.master_data)
        row["can_play"]=bool(row.agent==frappe.session.user and row.recording_consent and row.recording_status=="completed")
        result.append(row)
    frappe.local.response.setdefault("headers",{})["Cache-Control"]="no-store, private"
    return {"rows":result,"truncated":truncated,"limit":cap,"recording":{k:opts[k] for k in ("recording_enabled","record_incoming","record_outgoing")}}
