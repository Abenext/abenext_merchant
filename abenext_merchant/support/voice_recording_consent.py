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
