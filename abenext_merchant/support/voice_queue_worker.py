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
