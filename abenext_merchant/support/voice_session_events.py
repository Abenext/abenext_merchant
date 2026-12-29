"""Internal session registration; call only from authenticated orchestration."""
import frappe
from abenext_merchant.support.voice_session import DOCTYPE
from abenext_merchant.support.voice_conference import sid, call_from
from abenext_merchant.support.voice_access import identity
from abenext_merchant.support.voice_numbers import verified_numbers

def register(client, provider, cfg, root_call_sid, conference_sid, agent_call_sid, customer_call_sid, user, business_number):
    root = sid(root_call_sid,"CA")
    cf = sid(conference_sid,"CF")
    agent_call = sid(agent_call_sid,"CA")
    customer_call = sid(customer_call_sid,"CA")
    assignment = cfg.get("agents",{}).get(user,{})
    if agent_call == customer_call or assignment.get("enabled") is not True or not frappe.db.get_value("User",user,"enabled"):
        raise ValueError("Invalid agent assignment")
    if business_number not in assignment.get("numbers",[]) or business_number not in verified_numbers(provider,cfg):
        raise ValueError("Invalid business number")
    conference = client.conferences(cf).fetch()
    if conference.account_sid != provider["account_sid"] or conference.friendly_name != "aripay-"+root or conference.status != "in-progress":
        raise ValueError("Invalid conference")
    for leg in (agent_call,customer_call):
        participant = client.conferences(cf).participants(leg).fetch()
        if participant.call_sid != leg or participant.conference_sid != cf:
            raise ValueError("Invalid participant")
    agent_leg = client.calls(agent_call).fetch()
    endpoint = "client:"+identity(user)
    if agent_leg.account_sid!=provider["account_sid"] or agent_leg.sid!=agent_call or endpoint not in (call_from(agent_leg),agent_leg.to):
        raise ValueError("Agent identity mismatch")
    values = dict(root_call_sid=root,conference_sid=cf,agent_call_sid=agent_call,
                  customer_call_sid=customer_call,agent=user,business_number=business_number,status="active")
    existing = frappe.db.get_value(DOCTYPE,{"root_call_sid":root},"name")
    if existing:
        doc = frappe.get_doc(DOCTYPE,existing)
        if any(doc.get(k)!=v for k,v in values.items()):
            raise ValueError("Existing session differs")
        return doc.name
    return frappe.get_doc(dict(doctype=DOCTYPE,**values)).insert(ignore_permissions=True).name
