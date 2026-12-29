import frappe
from abenext_merchant.support.voice_access import agent_access
from abenext_merchant.support.voice_conference import sid

DOCTYPE="Abenext Pending Merchant Identification"

def install_schema():
    if frappe.session.user!="Administrator":
        frappe.throw("Administrator required",frappe.PermissionError)
    if frappe.db.exists("DocType",DOCTYPE):
        return
    frappe.get_doc({"doctype":"DocType","name":DOCTYPE,"module":"Abenext Merchant","custom":1,
        "autoname":"field:call_sid","fields":[
        {"fieldname":"call_sid","label":"Call SID","fieldtype":"Data","unique":1,"reqd":1},
        {"fieldname":"caller","label":"Caller","fieldtype":"Data"},
        {"fieldname":"business_number","label":"Business Number","fieldtype":"Data"},
        {"fieldname":"reason","label":"Reason","fieldtype":"Data"},
        {"fieldname":"status","label":"Status","fieldtype":"Select","options":"Pending\nResolved","default":"Pending"},
        {"fieldname":"task","label":"Follow Up Task","fieldtype":"Link","options":"Merchant Follow Up Task"}],
        "permissions":[{"role":"System Manager","read":1,"report":1}]}).insert()

def remember(root,caller,business_number,reason):
    root=sid(root,"CA")
    with frappe.cache().lock("aripay-unmatched-"+root,timeout=60,blocking_timeout=5):
        if not frappe.db.exists(DOCTYPE,root):
            frappe.get_doc({"doctype":DOCTYPE,"call_sid":root,"caller":caller,"business_number":business_number,"reason":reason,"status":"Pending"}).insert(ignore_permissions=True)
        frappe.db.commit()

@frappe.whitelist()
def pending():
    provider,cfg,agent,numbers=agent_access()
    return frappe.get_all(DOCTYPE,filters={"business_number":["in",numbers],"status":"Pending"},fields=["name","caller","business_number","reason","creation"],order_by="creation desc",limit_page_length=100)

@frappe.whitelist(methods=["POST"])
def resolve(name,master_data):
    provider,cfg,agent,numbers=agent_access()
    root=sid(name,"CA")
    merchant=frappe.get_doc("Master Data",master_data)
    merchant.check_permission("read")
    from abenext_merchant.support.voice_settings import operational_settings
    opts=operational_settings()
    with frappe.cache().lock("aripay-follow-up-"+root,timeout=60,blocking_timeout=5):
        row=frappe.db.get_value(DOCTYPE,root,["business_number","caller","status","task"],as_dict=True)
        if not row or row.business_number not in numbers:
            frappe.throw("Call unavailable",frappe.PermissionError)
        if row.status=="Resolved":
            return {"status":"Resolved"}
        subject="Call follow-up "+root
        existing=frappe.db.exists("Merchant Follow Up Task",{"task_name":subject})
        if existing:
            task=frappe.get_doc("Merchant Follow Up Task",existing)
            task.check_permission("read")
            if task.master_data!=merchant.name:
                frappe.throw("Existing task has a different merchant")
        else:
            task=frappe.get_doc({"doctype":"Merchant Follow Up Task","task_name":subject,
                "master_data":merchant.name,"mid_number":merchant.mid_number,
                "assigned_to":frappe.session.user,"status":"Open",
                "priority":opts["follow_up_priority"],
                "due_date":frappe.utils.add_days(frappe.utils.today(),opts["follow_up_due_days"]),
                "description":"Manual merchant identification for call "+root+" from "+str(row.caller or "")})
            task.insert()
            frappe.enqueue("abenext_merchant.support.voice_notifications.notify_task",task_name=task.name,enqueue_after_commit=True)
        frappe.db.set_value(DOCTYPE,root,{"status":"Resolved","task":task.name})
        frappe.db.commit()
        return {"status":"Resolved","task":task.name}
