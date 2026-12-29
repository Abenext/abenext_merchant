"""Opt-in external telephone participant for an existing verified conference."""
import frappe
from .voice_access import agent_access
from .voice_conference import sid, call_from
from .voice_conference_access import authorize, require_current
from .voice_transfer_state import context, pending
from .voice_transfer_policy import recording_blocks_transfer
from .twilio_provider import NUMBER

@frappe.whitelist(methods=["POST"])
def invite(root_call_sid, destination, confirm=None):
    root=sid(root_call_sid,"CA")
    if confirm!="ADD PARTICIPANT" or not NUMBER.fullmatch(destination or ""):
        frappe.throw("Enter an international phone number and confirm the invitation.")
    provider,cfg,agent,numbers=agent_access()
    if not frappe.conf.get("merchant_external_conference_enabled") in (1,"1",True) or agent.get("outgoing") is not True:
        frappe.throw("External conference calling is not enabled.",frappe.PermissionError)
    if cfg.get("live_calls") is not True and destination not in cfg.get("test_destinations",[]):
        frappe.throw("Destination is not authorized.",frappe.PermissionError)
    with frappe.cache().lock("aripay-transfer-"+root,timeout=120,blocking_timeout=5):
        client,state=context(root)
        conference,customer=authorize(client,state)
        if pending(root):
            frappe.throw("Finish the pending transfer first.")
        with frappe.cache().lock("aripay-recording-"+conference,timeout=60,blocking_timeout=5):
            require_current(state)
            authorize(client,state)
            if recording_blocks_transfer(client.conferences(conference).recordings.list(limit=20),provider["account_sid"]):
                frappe.throw("Stop recording before adding a third party.")
            if destination in numbers:
                frappe.throw("Cannot invite an assigned business number.")
            members=client.conferences(conference).participants.list(limit=10)
            if len(members)!=2 or {m.call_sid for m in members}!={state.agent_call_sid,customer}:
                frappe.throw("Only an existing two-party conference can add a participant.")
            if any(m.status!="connected" or m.hold for m in members):
                frappe.throw("Both participants must be connected and off hold.")
            customer_leg=client.calls(customer).fetch()
            if destination in (customer_leg.to,call_from(customer_leg)):
                frappe.throw("This number is already part of the call.")
            # Persist a fail-closed reservation before external creation. A lost
            # provider response must never cause an automatic repeat invitation.
            from .voice_transfer_state import save
            save(root,{"status":"external_uncertain","conference_sid":conference,
                "source_user":state.agent,"source_call_sid":state.agent_call_sid,
                "customer_call_sid":customer,"destination":destination})
            leg=client.conferences(conference).participants.create(
                from_=state.business_number,to=destination,beep="onEnter",
                start_conference_on_enter=True,end_conference_on_exit=False,
                timeout=25,time_limit=600)
            save(root,{"status":"external_invited","conference_sid":conference,
                "source_user":state.agent,"source_call_sid":state.agent_call_sid,
                "customer_call_sid":customer,"destination":destination,
                "target_call_sid":sid(leg.call_sid,"CA")})
            return {"status":"invited"}
