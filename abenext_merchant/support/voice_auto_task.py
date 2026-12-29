"""Internal automation: unique merchant match and authorized assignee required."""
import frappe
from abenext_merchant.support.voice_crm import normalize_number
from abenext_merchant.support.voice_conference import sid

def create_for_call(root_call_sid,caller,agent,reason):
    root=sid(root_call_sid,"CA")
    if reason not in ("Voicemail","Missed Call","Unreviewed Call"):
        raise ValueError("Invalid follow-up reason")
    if not agent or not frappe.db.get_value("User",agent,"enabled"):
        return {"status":"Needs assignment"}
    number=normalize_number(caller)
    if not number:
        return {"status":"Unmatched"}
    original=frappe.session.user
    try:
        frappe.set_user(agent)
        from abenext_merchant.support.voice_voicemail_management import merchant_matches
        matches=merchant_matches(number)
        if len(matches)!=1:
            return {"status":"Needs merchant selection"}
        merchant=matches[0]
        subject="Call follow-up "+root
        with frappe.cache().lock("aripay-follow-up-"+root,timeout=60,blocking_timeout=5):
            existing=frappe.db.exists("Merchant Follow Up Task",{"task_name":subject})
            if existing:
                return {"status":"Existing","name":existing}
            from abenext_merchant.support.voice_settings import operational_settings
            opts=operational_settings()
            task=frappe.get_doc({"doctype":"Merchant Follow Up Task","task_name":subject,
                "master_data":merchant.name,"mid_number":merchant.mid_number,
                "assigned_to":agent,"description":reason+" from "+number,
                "status":"Open","priority":opts["follow_up_priority"],
                "due_date":frappe.utils.add_days(frappe.utils.today(),opts["follow_up_due_days"])})
            task.insert()
            frappe.enqueue("abenext_merchant.support.voice_notifications.notify_task",task_name=task.name,enqueue_after_commit=True)
            frappe.db.commit()
            return {"status":"Created","name":task.name}
    finally:
        frappe.set_user(original)

def process_event(root_call_sid,reason):
    from twilio.rest import Client
    from abenext_merchant.support.voice_access import settings
    from abenext_merchant.support.voice_settings import operational_settings
    provider,cfg=settings()
    opts=operational_settings()
    if not opts["auto_voicemail_task" if reason=="Voicemail" else "auto_missed_call_task"]:
        return
    root=sid(root_call_sid,"CA")
    call=Client(provider["account_sid"],provider["auth_token"]).calls(root).fetch()
    if call.account_sid!=provider["account_sid"] or call.direction!="inbound":
        return
    from abenext_merchant.support.voice_numbers import verified_numbers
    number=normalize_number(call.to)
    if number not in verified_numbers(provider,cfg):
        return
    agent=opts["follow_up_default_agent"]
    assignment=cfg.get("agents",{}).get(agent,{})
    if assignment.get("enabled") is not True or number not in assignment.get("numbers",[]):
        from abenext_merchant.support.voice_unmatched import remember
        remember(root,normalize_number(call.from_),number,"Needs assignment")
        return {"status":"Needs assignment"}
    result=create_for_call(root,call.from_,agent,reason)
    if result.get("status") in ("Unmatched","Needs merchant selection","Needs assignment"):
        from abenext_merchant.support.voice_unmatched import remember
        remember(root,normalize_number(call.from_),number,result["status"])
    return result
