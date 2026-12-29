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


@frappe.whitelist(allow_guest=True,methods=["POST"])
def conference_join():
    provider,cfg,form=request_data("conference_join",module="voice_queue_events")
    if cfg.get("queue_dispatch_enabled") is not True or form.get("StatusCallbackEvent")!="participant-join":
        return {"status":"Ignored"}
    root=sid(form.get("CallSid"),"CA")
    if form.get("FriendlyName")!="aripay-"+root:
        return {"status":"Ignored"}
    cf=sid(form.get("ConferenceSid"),"CF")
    if not frappe.db.exists(DOCTYPE,root):
        return {"status":"Ignored"}
    frappe.enqueue("abenext_merchant.support.voice_queue_events.dispatch_joined_customer",
        root=root,conference_sid=cf,enqueue_after_commit=True)
    return {"status":"Accepted"}


def dispatch_joined_customer(root,conference_sid):
    from twilio.rest import Client
    from abenext_merchant.support.voice_access import settings
    from abenext_merchant.support.voice_queue_worker import dispatch_invitation
    from abenext_merchant.support.voice_crm import normalize_number
    provider,cfg=settings()
    if cfg.get("queue_dispatch_enabled") is not True:
        return
    root=sid(root,"CA")
    cf=sid(conference_sid,"CF")
    client=Client(provider["account_sid"],provider["auth_token"])
    with frappe.cache().lock("aripay-voice-queue-dispatch",timeout=120,blocking_timeout=5):
        row=frappe.db.get_value(DOCTYPE,root,["status","conference_sid","business_number","expires_at"],as_dict=True)
        if not row or row.status!="Waiting" or row.conference_sid not in (None,"",cf):
            return
        if frappe.utils.now_datetime()>=frappe.utils.get_datetime(row.expires_at):
            return
        conference=client.conferences(cf).fetch()
        call=client.calls(root).fetch()
        if conference.sid!=cf or conference.account_sid!=provider["account_sid"] or conference.friendly_name!="aripay-"+root or conference.status not in ("init","in-progress"):
            return
        if call.sid!=root or call.account_sid!=provider["account_sid"] or call.direction!="inbound" or call.status!="in-progress" or normalize_number(call.to)!=row.business_number:
            return
        if not any(p.call_sid==root and p.conference_sid==cf for p in client.conferences(cf).participants.list(limit=10)):
            return
        frappe.db.set_value(DOCTYPE,root,"conference_sid",cf)
        frappe.db.commit()
    # Existing dispatcher owns the invitation lock and rechecks Waiting state.
    dispatch_invitation(root)
