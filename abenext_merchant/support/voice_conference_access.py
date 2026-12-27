"""Internal authorization for conference controls; requires trusted server-side session state."""
import frappe
from abenext_merchant.support.voice_access import agent_access, identity
from abenext_merchant.support.voice_conference import sid

def authorize(client, state, target_user=None):
    provider, cfg, agent, numbers = agent_access()
    user = frappe.session.user
    if state.get("agent") != user or state.get("status") != "active":
        frappe.throw("Conference access denied", frappe.PermissionError)
    if state.get("business_number") not in numbers:
        frappe.throw("Number access denied", frappe.PermissionError)
    conference_sid = sid(state.get("conference_sid"), "CF")
    agent_sid = sid(state.get("agent_call_sid"), "CA")
    customer_sid = sid(state.get("customer_call_sid"), "CA")
    if agent_sid == customer_sid:
        frappe.throw("Invalid conference state", frappe.PermissionError)
    conference = client.conferences(conference_sid).fetch()
    if conference.sid != conference_sid or conference.account_sid != provider["account_sid"] or conference.status != "in-progress":
        frappe.throw("Conference unavailable", frappe.PermissionError)
    if conference.friendly_name != "aripay-" + sid(state.get("root_call_sid"), "CA"):
        frappe.throw("Conference mismatch", frappe.PermissionError)
    for participant_sid in (agent_sid, customer_sid):
        participant = client.conferences(conference_sid).participants(participant_sid).fetch()
        if participant.call_sid != participant_sid or participant.conference_sid != conference_sid:
            frappe.throw("Participant mismatch", frappe.PermissionError)
    from abenext_merchant.support.voice_security import agent_leg_matches
    if not agent_leg_matches(client.calls(agent_sid).fetch(),provider["account_sid"],agent_sid,"client:"+identity(user)):
        frappe.throw("Agent leg identity mismatch",frappe.PermissionError)
    if target_user is not None:
        target = cfg.get("agents", {}).get(target_user, {})
        if target_user == user or target.get("enabled") is not True or target.get("incoming") is not True or state["business_number"] not in target.get("numbers", []) or not frappe.db.get_value("User", target_user, "enabled"):
            frappe.throw("Transfer target unavailable", frappe.PermissionError)
        return conference_sid, customer_sid, identity(target_user)
    return conference_sid, customer_sid


def require_current(state):
    """Re-read ownership after acquiring the mutation lock, not before it."""
    from abenext_merchant.support.voice_security import owner_matches
    from abenext_merchant.support.voice_session import DOCTYPE
    fields=["agent","agent_call_sid","customer_call_sid","conference_sid","business_number","root_call_sid","status"]
    current=frappe.db.get_value(DOCTYPE,state["root_call_sid"],fields,as_dict=True)
    if not owner_matches(current,state):
        frappe.throw("Conference ownership changed",frappe.PermissionError)
