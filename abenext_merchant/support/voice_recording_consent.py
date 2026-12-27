"""Internal consent evidence. No recording is started by these helpers."""
import frappe
from abenext_merchant.support.voice_conference import sid
from abenext_merchant.support.voice_recording_policy import allowed

def remember_customer(provider,client,root_call_sid,customer_call_sid,granted):
    root=sid(root_call_sid,"CA")
    leg=sid(customer_call_sid,"CA")
    call=client.calls(leg).fetch()
    if call.account_sid!=provider["account_sid"] or (leg!=root and call.parent_call_sid!=root):
        raise ValueError("Customer leg mismatch")
    # Only invoke from authenticated customer consent callbacks.
    frappe.cache().set_value("aripay-recording-customer-"+root,{"leg":leg,"granted":granted is True},expires_in_sec=14400)

def eligible(state,direction,agent_granted):
    root=sid(state.root_call_sid,"CA")
    evidence=frappe.cache().get_value("aripay-recording-customer-"+root) or {}
    return bool(state.status=="active" and evidence.get("leg")==state.customer_call_sid
        and allowed(direction,evidence.get("granted") is True,agent_granted is True))


def remember_outgoing_customer(provider,client,row,granted):
    from abenext_merchant.support.voice_outgoing_policy import customer_matches
    root=sid(row.root_call_sid,"CA")
    leg=sid(row.customer_call_sid,"CA")
    if not customer_matches(client.calls(leg).fetch(),provider["account_sid"],leg,row.business_number,row.destination):
        raise ValueError("Customer leg mismatch")
    # The signed customer callback resolves a persisted, unique REST call SID.
    # A denial is sticky: later duplicate callbacks cannot upgrade it.
    key="aripay-recording-customer-"+root
    with frappe.cache().lock(key+":lock",timeout=15,blocking_timeout=3):
        prior=frappe.cache().get_value(key)
        if prior and (prior.get("leg")!=leg or prior.get("granted") is not True):
            granted=False
        frappe.cache().set_value(key,{"leg":leg,"granted":granted is True},expires_in_sec=28800)
