"""Internal transfer orchestration primitives. No public RPC until durable transfer state exists."""
import frappe
from abenext_merchant.support.voice_conference_access import authorize
from abenext_merchant.support.voice_conference import invite_agent, sid

def start_invitation(client, state, target_user, mode):
    if mode not in ("warm","blind"):
        raise ValueError("Invalid transfer mode")
    conference, customer, target_identity = authorize(client,state,target_user)
    # Both modes retain the original agent until the target actually joins.
    # Caller must serialize invitations and persist returned leg before allowing another.
    participant = invite_agent(client,conference,state["business_number"],target_identity)
    return {"conference_sid":conference,"target_call_sid":sid(participant.call_sid,"CA"),
            "target_user":target_user,"mode":mode,"status":"invited"}

def verify_join(client, state, transfer):
    from abenext_merchant.support.voice_access import identity
    conference, customer, target_identity = authorize(client,state,transfer["target_user"])
    if transfer.get("conference_sid") != conference or transfer.get("status") != "invited":
        raise ValueError("Transfer mismatch")
    target_sid = sid(transfer["target_call_sid"],"CA")
    if target_sid in (state["agent_call_sid"],customer):
        raise ValueError("Invalid transfer participant")
    leg = client.calls(target_sid).fetch()
    participant = client.conferences(conference).participants(target_sid).fetch()
    if leg.to != "client:"+target_identity or leg.status != "in-progress" or participant.status != "connected":
        frappe.throw("Target agent has not joined")
    return target_sid

def set_transfer_wait(client,state,transfer,waiting):
    from abenext_merchant.support.voice_access import agent_access
    from abenext_merchant.support.voice_conference import audio_url
    if not isinstance(waiting,bool):
        raise ValueError("Invalid waiting state")
    conference,customer,_ = authorize(client,state,transfer["target_user"])
    if transfer.get("conference_sid") != conference or transfer.get("status") != "invited":
        raise ValueError("Transfer mismatch")
    _,cfg,_,_ = agent_access()
    kwargs = {"hold":waiting}
    if waiting:
        base = cfg.get("public_base_url","").rstrip("/")
        kwargs.update(hold_url=audio_url(base+"/api/method/abenext_merchant.support.voice_music.transfer"),hold_method="POST")
    return client.conferences(conference).participants(customer).update(**kwargs)
