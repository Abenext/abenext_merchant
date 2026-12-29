"""Opt-in external telephone participant for an existing verified conference."""
import frappe
from functools import wraps
from redis.exceptions import LockError


def lock_safe(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except LockError:
            frappe.db.rollback()
            return {"status":"operation_busy","retry_status":True}
    return wrapped

from .voice_access import agent_access
from .voice_conference import sid, call_from
from .voice_conference_access import authorize, require_current
from .voice_transfer_state import context, pending
from .voice_transfer_policy import recording_blocks_transfer
from .twilio_provider import NUMBER

@frappe.whitelist(methods=["POST"])
@lock_safe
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
        journal=pending(root)
        if journal and external_state(client,provider,state,journal)=="ended":
            from .voice_transfer_state import clear
            clear(root)
        elif journal:
            frappe.throw("Finish the pending invitation or transfer first.")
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


def external_state(client,provider,state,journal):
    if not journal:
        return "none"
    if journal.get("status") not in ("external_invited","external_removing"):
        return "uncertain" if journal.get("status")=="external_uncertain" else "transfer_pending"
    if (journal.get("source_user"),journal.get("source_call_sid"),journal.get("customer_call_sid"),journal.get("conference_sid"))!=(state.agent,state.agent_call_sid,state.customer_call_sid,state.conference_sid):
        raise ValueError("Invitation ownership mismatch")
    target=sid(journal.get("target_call_sid"),"CA")
    if target in (state.agent_call_sid,state.customer_call_sid):
        raise ValueError("Invalid external participant")
    leg=client.calls(target).fetch()
    if leg.sid!=target or leg.account_sid!=provider["account_sid"] or leg.to!=journal["destination"] or call_from(leg)!=state.business_number:
        raise ValueError("External leg mismatch")
    from .voice_transfer_policy import TERMINAL
    if leg.status in TERMINAL:
        members=client.conferences(state.conference_sid).participants.list(limit=10)
        return "connecting" if any(m.call_sid==target for m in members) else "ended"
    if leg.status!="in-progress":
        return "ringing"
    members=client.conferences(state.conference_sid).participants.list(limit=10)
    return "connected" if any(m.call_sid==target and m.conference_sid==state.conference_sid and m.status=="connected" for m in members) else "connecting"

@frappe.whitelist(methods=["POST"])
@lock_safe
def status(root_call_sid):
    root=sid(root_call_sid,"CA")
    with frappe.cache().lock("aripay-transfer-"+root,timeout=120,blocking_timeout=1):
        provider,_,agent,_=agent_access()
        client,state=context(root)
        require_current(state)
        authorize(client,state)
        journal=pending(root)
        result=external_state(client,provider,state,journal)
        if result=="ended":
            from .voice_transfer_state import clear
            clear(root)
        return {"status":result,"destination":journal.get("destination") if result!="none" and journal else None,
            "enabled":bool(frappe.conf.get("merchant_external_conference_enabled") in (1,"1",True) and agent.get("outgoing") is True)}

@frappe.whitelist(methods=["POST"])
@lock_safe
def remove(root_call_sid,confirm=None):
    root=sid(root_call_sid,"CA")
    if confirm!="REMOVE PARTICIPANT":
        frappe.throw("Explicit removal confirmation required.")
    with frappe.cache().lock("aripay-transfer-"+root,timeout=120,blocking_timeout=5):
        provider,_,_,_=agent_access()
        client,state=context(root)
        require_current(state)
        authorize(client,state)
        journal=pending(root)
        result=external_state(client,provider,state,journal)
        if result in ("none","uncertain","transfer_pending"):
            frappe.throw("No verified external participant can be removed.")
        from .voice_transfer_state import save,clear
        if result!="ended":
            target=sid(journal["target_call_sid"],"CA")
            journal["status"]="external_removing"
            save(root,journal)
            leg=client.calls(target).fetch()
            from .voice_transfer_policy import TERMINAL
            if leg.status not in TERMINAL:
                client.calls(target).update(status="completed" if leg.status=="in-progress" else "canceled")
            if external_state(client,provider,state,journal)!="ended":
                return {"status":"removal_pending"}
        clear(root)
        return {"status":"removed"}
