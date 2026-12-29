"""Signed status callbacks; verify provider leg before changing queue state."""
import frappe
from abenext_merchant.support.voice_webhooks import request_data
from abenext_merchant.support.voice_queue_state import DOCTYPE
from abenext_merchant.support.voice_access import identity
from abenext_merchant.support.voice_conference import sid

@frappe.whitelist(allow_guest=True,methods=["POST"])
def invitation():
    from twilio.rest import Client
    provider,cfg,form = request_data("invitation",module="voice_queue_events")
    leg = sid(form.get("CallSid"),"CA")
    status = form.get("CallStatus")
    if status not in ("in-progress","busy","failed","no-answer","canceled","completed"):
        return {"status":"Ignored"}
    client = Client(provider["account_sid"],provider["auth_token"])
    call = client.calls(leg).fetch()
    rows = frappe.db.sql("select name, assigned_agent, conference_sid, root_call_sid, business_number, status, expires_at from `tabAbenext Voice Queue` where invited_call_sid=%s for update",(leg,),as_dict=True)
    if not rows or rows[0].status!="Inviting":
        return {"status":"Ignored"}
    row = rows[0]
    if call.account_sid!=provider["account_sid"] or call.to!="client:"+identity(row.assigned_agent):
        frappe.throw("Invitation identity mismatch",frappe.PermissionError)
    if status=="in-progress" and call.status=="in-progress":
        conference = client.conferences(sid(row.conference_sid,"CF")).fetch()
        if conference.account_sid!=provider["account_sid"] or conference.friendly_name!="aripay-"+row.root_call_sid:
            frappe.throw("Conference mismatch",frappe.PermissionError)
        members = client.conferences(row.conference_sid).participants.list()
        if any(p.call_sid==leg and p.status=="connected" for p in members) and any(p.call_sid==row.root_call_sid for p in members):
            from abenext_merchant.support.voice_session_events import register
            register(client,provider,cfg,row.root_call_sid,row.conference_sid,leg,row.root_call_sid,row.assigned_agent,row.business_number)
            frappe.db.set_value(DOCTYPE,row.name,"status","Connected")
            return {"status":"Connected"}
    if call.status in ("busy","failed","no-answer","canceled","completed"):
        expired = frappe.utils.now_datetime() >= frappe.utils.get_datetime(row.expires_at)
        frappe.db.set_value(DOCTYPE,row.name,{"status":"Waiting","assigned_agent":None,"invited_call_sid":None})
        if not expired:
            frappe.enqueue("abenext_merchant.support.voice_queue_worker.dispatch_invitation",queue_name=row.name,enqueue_after_commit=True)
        return {"status":"Waiting","expired":expired}
    return {"status":"Pending"}
