"""Voicemail inbox scoped to assigned business numbers and merchant permissions."""
import frappe
from abenext_merchant.support.voice_access import agent_access
from abenext_merchant.support.voice_queue_state import DOCTYPE
from abenext_merchant.support.voice_crm import normalize_number,create_follow_up
from abenext_merchant.support.voice_conference import sid, call_from

def authorized_row(name):
    provider,cfg,agent,numbers = agent_access()
    row = frappe.db.get_value(DOCTYPE,name,["name","root_call_sid","business_number","voicemail_consent","voicemail_recording_sid","voicemail_status"],as_dict=True)
    if not row or row.business_number not in numbers or not row.voicemail_consent or not row.voicemail_recording_sid:
        frappe.throw("Voicemail unavailable",frappe.PermissionError)
    return provider,row

def merchant_matches(number):
    if not number:
        return []
    # Permission-aware exact variants; ambiguous matches require user selection.
    variants = [number,number[1:]]
    if number.startswith("+1") and len(number)==12:
        n=number[2:]
        variants.extend([n,n[:3]+"-"+n[3:6]+"-"+n[6:],"("+n[:3]+") "+n[3:6]+"-"+n[6:]])
    rows = frappe.get_list("Master Data",or_filters=[["cell_number","in",variants],["business_phone_number","in",variants]],fields=["name","business_dba","mid_number"],limit_page_length=20)
    return rows

@frappe.whitelist()
def inbox():
    provider,cfg,agent,numbers = agent_access()
    return frappe.get_all(DOCTYPE,filters={"business_number":["in",numbers],"voicemail_consent":1,"voicemail_recording_sid":["!=",""]},fields=["name","business_number","queued_at","voicemail_status"],order_by="queued_at desc",limit_page_length=100)

@frappe.whitelist()
def details(name):
    from twilio.rest import Client
    provider,row = authorized_row(name)
    call = Client(provider["account_sid"],provider["auth_token"]).calls(sid(row.root_call_sid,"CA")).fetch()
    if call.account_sid!=provider["account_sid"] or normalize_number(call.to)!=row.business_number:
        frappe.throw("Call identity mismatch",frappe.PermissionError)
    number=normalize_number(call_from(call))
    return {"name":row.name,"caller":number,"merchants":merchant_matches(number),"status":row.voicemail_status or "New"}

@frappe.whitelist(methods=["POST"])
def set_status(name,status):
    authorized_row(name)
    if status not in ("New","Listened","Resolved"):
        frappe.throw("Invalid voicemail status")
    with frappe.cache().lock("aripay-voicemail-status-"+name,timeout=30,blocking_timeout=5):
        current=frappe.db.get_value(DOCTYPE,name,"voicemail_status")
        if current=="Resolved" and status=="Listened":
            return {"status":current}
        frappe.db.set_value(DOCTYPE,name,"voicemail_status",status)
        frappe.db.commit()
    return {"status":status}

@frappe.whitelist(methods=["POST"])
def create_task(name,master_data):
    info=details(name)
    if master_data not in [m.name for m in info["merchants"]]:
        frappe.throw("Select a matching merchant",frappe.PermissionError)
    root=sid(name,"CA")
    merchant=frappe.get_doc("Master Data",master_data)
    merchant.check_permission("read")
    from abenext_merchant.support.voice_settings import operational_settings
    opts=operational_settings()
    with frappe.cache().lock("aripay-follow-up-"+root,timeout=60,blocking_timeout=5):
        subject="Call follow-up "+root
        existing=frappe.db.exists("Merchant Follow Up Task",{"task_name":subject})
        if existing:
            task=frappe.get_doc("Merchant Follow Up Task",existing)
            task.check_permission("read")
            if task.master_data!=master_data:
                frappe.throw("Existing task has a different merchant")
            return {"name":task.name,"status":"Existing"}
        task=frappe.get_doc({"doctype":"Merchant Follow Up Task","task_name":subject,"master_data":master_data,"assigned_to":frappe.session.user,"description":"Voicemail follow-up from "+str(info["caller"]),"status":"Open","priority":opts["follow_up_priority"],"due_date":frappe.utils.add_days(frappe.utils.today(),opts["follow_up_due_days"])})
        task.insert()
        frappe.enqueue("abenext_merchant.support.voice_notifications.notify_task",task_name=task.name,enqueue_after_commit=True)
        frappe.db.commit()
        return {"name":task.name,"status":"Created"}

@frappe.whitelist()
def audio(name):
    import requests
    from twilio.rest import Client
    from werkzeug.wrappers import Response
    provider,row=authorized_row(name)
    rec=sid(row.voicemail_recording_sid,"RE")
    recording=Client(provider["account_sid"],provider["auth_token"]).recordings(rec).fetch()
    if recording.account_sid!=provider["account_sid"] or recording.call_sid!=row.root_call_sid:
        frappe.throw("Recording identity mismatch",frappe.PermissionError)
    url="https://api.twilio.com/2010-04-01/Accounts/"+sid(provider["account_sid"],"AC")+"/Recordings/"+rec+".mp3"
    with requests.get(url,auth=(provider["account_sid"],provider["auth_token"]),timeout=(5,20),stream=True,allow_redirects=False) as response:
        response.raise_for_status()
        if response.status_code!=200 or not response.headers.get("Content-Type","").startswith("audio/"):
            frappe.throw("Recording unavailable")
        data=bytearray()
        for chunk in response.iter_content(65536):
            data.extend(chunk)
            if len(data)>20*1024*1024:
                frappe.throw("Recording too large")
    return Response(bytes(data),content_type="audio/mpeg",headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})
