import frappe
from abenext_merchant.support.voice_access import agent_access
from abenext_merchant.support.voice_conference import sid

DOCTYPE="AriPay Pending Merchant Identification"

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
