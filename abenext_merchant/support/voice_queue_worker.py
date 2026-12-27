"""Queue worker planning. No telephony mutations until dispatch is wired."""
import frappe
from abenext_merchant.support.voice_queue_state import DOCTYPE
from abenext_merchant.support.voice_queue import next_agents, timeout_policy
from abenext_merchant.support.voice_access import settings

def plan_pending(limit=100):
    provider,cfg = settings()
    now = frappe.utils.now_datetime()
    rows = frappe.get_all(DOCTYPE,filters={"status":"Waiting"},
        fields=["name","root_call_sid","business_number","expires_at","conference_sid"],
        order_by="queued_at asc, name asc",limit_page_length=max(1,min(int(limit),100)))
    decisions = []
    reserved = set()
    for row in rows:
        expiry = timeout_policy(frappe.utils.get_datetime(row.expires_at),now)
        if expiry:
            decisions.append({"queue":row.name,"action":"Expire","policy":expiry})
            continue
        if not row.conference_sid:
            continue
        agents = [a for a in next_agents(provider,cfg,row.business_number) if a not in reserved]
        if agents:
            reserved.update(agents)
            decisions.append({"queue":row.name,"action":"Invite","agents":agents})
    return decisions

def dispatch_invitation(queue_name):
    """Internal job only. Ambiguous REST failures retain claim for reconciliation."""
    from twilio.rest import Client
    from abenext_merchant.support.voice_conference_dial import invite_incoming_agent
    provider,cfg = settings()
    if cfg.get("queue_dispatch_enabled") is not True:
        return {"status":"Disabled"}
    with frappe.cache().lock("aripay-voice-queue-dispatch",timeout=120,blocking_timeout=1):
        rows = frappe.db.sql("select name, root_call_sid, business_number, expires_at, conference_sid, status from `tabAriPay Voice Queue` where name=%s for update",(queue_name,),as_dict=True)
        if not rows or rows[0].status!="Waiting":
            return {"status":"Skipped"}
        row = rows[0]
        if not row.conference_sid or timeout_policy(frappe.utils.get_datetime(row.expires_at),frappe.utils.now_datetime()):
            return {"status":"Skipped"}
        agents = next_agents(provider,cfg,row.business_number)
        agents = [a for a in agents if not frappe.db.exists(DOCTYPE,{"assigned_agent":a,"status":"Inviting"})]
        if not agents:
            return {"status":"Waiting"}
        user = agents[0]
        frappe.db.set_value(DOCTYPE,row.name,{"status":"Inviting","assigned_agent":user})
        frappe.db.commit()
        client = Client(provider["account_sid"],provider["auth_token"])
        participant = invite_incoming_agent(client,provider,cfg,row.root_call_sid,row.conference_sid,row.business_number,user)
        frappe.db.set_value(DOCTYPE,row.name,"invited_call_sid",participant.call_sid)
        frappe.db.commit()
        return {"status":"Inviting","participant_sid":participant.call_sid}
