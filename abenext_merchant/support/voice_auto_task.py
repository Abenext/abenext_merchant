"""Internal automation: unique merchant match and authorized assignee required."""
import frappe
from abenext_merchant.support.voice_crm import normalize_number
from abenext_merchant.support.voice_conference import sid

def create_for_call(root_call_sid,caller,agent,reason):
    root=sid(root_call_sid,"CA")
    if reason not in ("Voicemail","Missed Call"):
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
            from abenext_merchant.support.voice_crm import create_follow_up
            task=create_follow_up(merchant.name,subject,reason+" from "+number)
            frappe.db.commit()
            return {"status":"Created","name":task["name"]}
    finally:
        frappe.set_user(original)
