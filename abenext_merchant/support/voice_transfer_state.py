import frappe
from abenext_merchant.support.voice_access import agent_access
from abenext_merchant.support.voice_session import DOCTYPE
from abenext_merchant.support.voice_conference import sid
from abenext_merchant.support.voice_transfer import start_invitation,verify_join

def context(root):
    from twilio.rest import Client
    provider,cfg,agent,numbers=agent_access()
    state=frappe.db.get_value(DOCTYPE,sid(root,"CA"),["root_call_sid","conference_sid","agent_call_sid","customer_call_sid","business_number","status","agent"],as_dict=True)
    if not state or state.agent!=frappe.session.user or state.business_number not in numbers:
        frappe.throw("Transfer unavailable",frappe.PermissionError)
    return Client(provider["account_sid"],provider["auth_token"]),state

@frappe.whitelist(methods=["POST"])
def invite(root_call_sid,target_user,mode="warm"):
    root=sid(root_call_sid,"CA")
    with frappe.cache().lock("aripay-transfer-"+root,timeout=120,blocking_timeout=5):
        client,state=context(root)
        key="aripay-transfer-state-"+root
        if frappe.cache().get_value(key):
            frappe.throw("Transfer already pending")
        frappe.cache().set_value(key,{"status":"uncertain"},expires_in_sec=14400)
        transfer=start_invitation(client,state,target_user,mode)
        frappe.cache().set_value(key,transfer,expires_in_sec=14400)
        return {"status":"invited"}

@frappe.whitelist(methods=["POST"])
def complete(root_call_sid):
    root=sid(root_call_sid,"CA")
    with frappe.cache().lock("aripay-transfer-"+root,timeout=120,blocking_timeout=5):
        client,state=context(root)
        key="aripay-transfer-state-"+root
        transfer=frappe.cache().get_value(key)
        if not transfer or transfer.get("status")!="invited":
            frappe.throw("Transfer unavailable")
        target=verify_join(client,state,transfer)
        client.conferences(state.conference_sid).participants(state.customer_call_sid).update(hold=False)
        client.conferences(state.conference_sid).participants(state.agent_call_sid).delete()
        frappe.db.set_value(DOCTYPE,root,{"agent":transfer["target_user"],"agent_call_sid":target})
        frappe.db.commit()
        frappe.cache().delete_value(key)
        return {"status":"transferred"}
