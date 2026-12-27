"""Serialized, consent-aware transfer with recoverable invitation state."""
import json
import frappe
from abenext_merchant.support.voice_access import agent_access, identity
from abenext_merchant.support.voice_session import DOCTYPE
from abenext_merchant.support.voice_conference import sid, audio_url
from abenext_merchant.support.voice_conference_access import authorize
from abenext_merchant.support.voice_transfer import start_invitation, verify_join
from abenext_merchant.support.voice_transfer_policy import target_state, recording_blocks_transfer


def context(root):
    from twilio.rest import Client
    provider,cfg,agent,numbers=agent_access()
    state=frappe.db.get_value(DOCTYPE,sid(root,"CA"),["root_call_sid","conference_sid","agent_call_sid","customer_call_sid","business_number","status","agent"],as_dict=True)
    if not state or state.agent!=frappe.session.user or state.business_number not in numbers or state.status!="active":
        frappe.throw("Transfer unavailable",frappe.PermissionError)
    return Client(provider["account_sid"],provider["auth_token"]),state


def transfer_key(root):
    return "aripay-transfer-state-"+root


def pending(root):
    # Database journal survives worker restarts and Redis eviction.
    raw=frappe.db.get_value(DOCTYPE,root,"transfer_journal")
    return json.loads(raw) if raw else frappe.cache().get_value(transfer_key(root))


def save(root, transfer):
    frappe.db.set_value(DOCTYPE,root,"transfer_journal",json.dumps(transfer))
    frappe.db.commit()
    frappe.cache().set_value(transfer_key(root),transfer,expires_in_sec=28800)


def clear(root):
    frappe.db.set_value(DOCTYPE,root,"transfer_journal",None)
    frappe.db.commit()
    frappe.cache().delete_value(transfer_key(root))


def hold(client, state, cfg, value):
    kwargs={"hold":value}
    if value:
        kwargs.update(hold_url=audio_url(cfg["public_base_url"].rstrip("/")+"/api/method/abenext_merchant.support.voice_music.transfer"),hold_method="POST")
    return client.conferences(state.conference_sid).participants(state.customer_call_sid).update(**kwargs)


@frappe.whitelist(methods=["POST"])
def invite(root_call_sid,target_user,mode="warm"):
    from abenext_merchant.support.voice_presence import lock, snapshot
    root=sid(root_call_sid,"CA")
    if mode not in ("warm","blind"):
        frappe.throw("Invalid transfer mode")
    with frappe.cache().lock("aripay-transfer-"+root,timeout=120,blocking_timeout=5):
        client,state=context(root)
        provider,cfg,_,_=agent_access()
        conference,customer,_=authorize(client,state,target_user)
        if pending(root):
            frappe.throw("Transfer already pending")
        with lock(target_user):
            online,counts=snapshot([target_user],provider)
            if target_user not in online or counts.get(target_user,1):
                frappe.throw("Target agent is busy or offline")
            with frappe.cache().lock("aripay-recording-"+conference,timeout=60,blocking_timeout=5):
                if recording_blocks_transfer(client.conferences(conference).recordings.list(limit=20),provider["account_sid"]):
                    frappe.throw("Stop recording before transferring to another agent")
                original_hold=bool(client.conferences(conference).participants(customer).fetch().hold)
                intent={"status":"uncertain","target_user":target_user,"mode":mode,"conference_sid":conference,"original_hold":original_hold,
                        "source_user":state.agent,"source_call_sid":state.agent_call_sid,"customer_call_sid":state.customer_call_sid}
                save(root,intent)
                # Both modes keep the customer private while target rings.
                # Blind mode completes without a consultation after verified join.
                hold(client,state,cfg,True)
                transfer=start_invitation(client,state,target_user,mode)
                transfer.update(original_hold=original_hold,source_user=state.agent,
                                source_call_sid=state.agent_call_sid,customer_call_sid=state.customer_call_sid)
                save(root,transfer)
        return {"status":"invited","mode":mode}


@frappe.whitelist(methods=["POST"])
def status(root_call_sid):
    root=sid(root_call_sid,"CA")
    with frappe.cache().lock("aripay-transfer-"+root,timeout=120,blocking_timeout=5):
        client,state=context(root)
        transfer=pending(root)
        if not transfer:
            return {"status":"none"}
        if transfer.get("status")!="invited":
            return {"status":"uncertain"}
        provider,_,_,_=agent_access()
        authorize(client,state,transfer["target_user"])
        result=target_state(client,provider["account_sid"],state.conference_sid,transfer["target_call_sid"],"client:"+identity(transfer["target_user"]))
        return {"status":result,"mode":transfer["mode"]}


@frappe.whitelist(methods=["POST"])
def complete(root_call_sid):
    root=sid(root_call_sid,"CA")
    with frappe.cache().lock("aripay-transfer-"+root,timeout=120,blocking_timeout=5):
        client,state=context(root)
        transfer=pending(root)
        if not transfer or transfer.get("status")!="invited":
            frappe.throw("Transfer unavailable")
        target=verify_join(client,state,transfer)
        _,cfg,_,_=agent_access()
        # Persist handover before removing the old agent. The new owner can
        # control the call even if the old participant removal fails.
        transfer.update(status="handover",source_user=state.agent,source_call_sid=state.agent_call_sid,
                        customer_call_sid=state.customer_call_sid)
        save(root,transfer)
        frappe.db.set_value(DOCTYPE,root,{"agent":transfer["target_user"],"agent_call_sid":target})
        frappe.db.commit()
        try:
            from abenext_merchant.support.voice_transfer_recovery import finish_handover
            provider,_,_,_=agent_access()
            if not finish_handover(client,provider,cfg,state,transfer):
                return {"status":"handover_pending"}
        except Exception:
            frappe.log_error(title="Voice transfer handover requires reconciliation")
            return {"status":"handover_pending"}
        clear(root)
        return {"status":"transferred"}


@frappe.whitelist(methods=["POST"])
def cancel(root_call_sid):
    root=sid(root_call_sid,"CA")
    with frappe.cache().lock("aripay-transfer-"+root,timeout=120,blocking_timeout=5):
        client,state=context(root)
        transfer=pending(root)
        if not transfer or transfer.get("status") not in ("invited","cancelling"):
            frappe.throw("Transfer cannot be safely cancelled; reconcile provider state")
        provider,cfg,_,_=agent_access()
        conference,_,target_identity=authorize(client,state,transfer["target_user"])
        target=sid(transfer["target_call_sid"],"CA")
        if target in (state.agent_call_sid,state.customer_call_sid):
            frappe.throw("Invalid transfer target")
        result=target_state(client,provider["account_sid"],conference,target,"client:"+target_identity)
        if result!="ended":
            # Persist cancellation intent before the external mutation.
            transfer["status"]="cancelling"
            save(root,transfer)
            leg=client.calls(target).fetch()
            client.calls(target).update(status="completed" if leg.status=="in-progress" else "canceled")
            if target_state(client,provider["account_sid"],conference,target,"client:"+target_identity)!="ended":
                return {"status":"cancellation_pending"}
        hold(client,state,cfg,transfer["original_hold"])
        clear(root)
        return {"status":"cancelled"}
