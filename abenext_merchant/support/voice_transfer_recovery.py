"""Reconcile verified transfer legs without redialing or guessing ownership."""
from abenext_merchant.support.voice_conference import sid, call_from
from abenext_merchant.support.voice_transfer_policy import TERMINAL,target_state


def source_ended(client,account,source,endpoint):
    leg=client.calls(sid(source,"CA")).fetch()
    if leg.sid!=source or leg.account_sid!=account or endpoint not in (call_from(leg),leg.to):
        raise ValueError("Source leg mismatch")
    return leg.status in TERMINAL


def finish_handover(client,provider,cfg,state,transfer):
    from abenext_merchant.support.voice_access import identity
    from abenext_merchant.support.voice_transfer_state import hold
    account=provider["account_sid"]
    conference=sid(state.conference_sid,"CF")
    root=sid(state.root_call_sid,"CA")
    source=sid(transfer["source_call_sid"],"CA")
    target=sid(transfer["target_call_sid"],"CA")
    customer=sid(state.customer_call_sid,"CA")
    if len({source,target,customer})!=3 or transfer["conference_sid"]!=conference or transfer["customer_call_sid"]!=customer:
        raise ValueError("Transfer journal mismatch")
    cf=client.conferences(conference).fetch()
    if cf.sid!=conference or cf.account_sid!=account or cf.friendly_name!="aripay-"+root or cf.status!="in-progress":
        return False
    if target_state(client,account,conference,target,"client:"+identity(transfer["target_user"]))!="joined":
        return False
    members=client.conferences(conference).participants.list()
    if not any(p.call_sid==customer and p.status=="connected" for p in members):
        return False
    endpoint="client:"+identity(transfer["source_user"])
    if not source_ended(client,account,source,endpoint):
        if not any(p.call_sid==source for p in members):
            return False
        client.conferences(conference).participants(source).delete()
        if not source_ended(client,account,source,endpoint):
            return False
    # Never unhold while the old agent remains connected.
    if any(p.call_sid==source for p in client.conferences(conference).participants.list()):
        return False
    if target_state(client,account,conference,target,"client:"+identity(transfer["target_user"]))!="joined":
        return False
    hold(client,state,cfg,False)
    return True


def reconcile():
    import frappe
    from abenext_merchant.support.voice_access import settings,identity
    from abenext_merchant.support.voice_provider_busy import make_client
    from abenext_merchant.support.voice_session import DOCTYPE
    from abenext_merchant.support.voice_transfer_state import pending,clear,hold
    try:
        provider,cfg=settings()
    except (OSError,ValueError):
        return
    if not frappe.db.exists("DocType",DOCTYPE) or not frappe.get_meta(DOCTYPE).has_field("transfer_journal"):
        return
    client=make_client(provider)
    for row in frappe.get_all(DOCTYPE,filters={"transfer_journal":["is","set"]},fields=["name"],order_by="modified asc",limit_page_length=100):
        try:
            with frappe.cache().lock("aripay-transfer-"+row.name,timeout=120,blocking_timeout=5):
                state=frappe.get_doc(DOCTYPE,row.name)
                transfer=pending(row.name)
                if not transfer:
                    continue
                cf=client.conferences(sid(state.conference_sid,"CF")).fetch()
                if cf.account_sid!=provider["account_sid"] or cf.friendly_name!="aripay-"+sid(state.root_call_sid,"CA"):
                    continue
                if transfer.get("status") in ("external_invited","external_removing"):
                    # Only the persisted and independently verified external leg
                    # may be disconnected. Never mutate either original leg.
                    from abenext_merchant.support.voice_external_conference import external_state
                    result=external_state(client,provider,state,transfer)
                    if result=="ended":
                        clear(row.name)
                        continue
                    agent=client.calls(sid(state.agent_call_sid,"CA")).fetch()
                    customer=client.calls(sid(state.customer_call_sid,"CA")).fetch()
                    if agent.account_sid!=provider["account_sid"] or customer.account_sid!=provider["account_sid"]:
                        continue
                    if agent.sid!=state.agent_call_sid or customer.sid!=state.customer_call_sid:
                        continue
                    if "client:"+identity(state.agent) not in (call_from(agent),agent.to):
                        continue
                    if cf.status=="completed" or agent.status in TERMINAL or customer.status in TERMINAL:
                        target=sid(transfer["target_call_sid"],"CA")
                        leg=client.calls(target).fetch()
                        if leg.sid!=target or leg.account_sid!=provider["account_sid"] or leg.to!=transfer["destination"] or call_from(leg)!=state.business_number:
                            continue
                        if leg.status not in TERMINAL:
                            client.calls(target).update(status="completed" if leg.status=="in-progress" else "canceled")
                        if external_state(client,provider,state,transfer)=="ended":
                            clear(row.name)
                    continue
                if transfer.get("status")=="external_uncertain":
                    # Do not discard an unverified invitation or guess its SID,
                    # even if the original conference has ended.
                    continue
                if cf.status=="completed":
                    clear(row.name)
                    continue
                if state.status!="active" or transfer.get("conference_sid")!=state.conference_sid or transfer.get("customer_call_sid")!=state.customer_call_sid:
                    continue
                if transfer.get("status")=="handover":
                    # If commit was interrupted, only resume from the exact
                    # recorded source/target ownership, never an unrelated user.
                    if (state.agent,state.agent_call_sid)==(transfer["source_user"],transfer["source_call_sid"]):
                        if target_state(client,provider["account_sid"],state.conference_sid,transfer["target_call_sid"],"client:"+identity(transfer["target_user"]))!="joined":
                            continue
                        frappe.db.set_value(DOCTYPE,row.name,{"agent":transfer["target_user"],"agent_call_sid":transfer["target_call_sid"]})
                        frappe.db.commit()
                    elif (state.agent,state.agent_call_sid)!=(transfer["target_user"],transfer["target_call_sid"]):
                        continue
                    if finish_handover(client,provider,cfg,state,transfer):
                        clear(row.name)
                elif transfer.get("status") in ("invited","cancelling"):
                    if (state.agent,state.agent_call_sid)!=(transfer["source_user"],transfer["source_call_sid"]):
                        continue
                    target=sid(transfer["target_call_sid"],"CA")
                    if target in (state.agent_call_sid,state.customer_call_sid):
                        continue
                    result=target_state(client,provider["account_sid"],state.conference_sid,target,"client:"+identity(transfer["target_user"]))
                    if result=="ended":
                        members=client.conferences(state.conference_sid).participants.list()
                        if all(any(p.call_sid==s and p.status=="connected" for p in members) for s in (state.agent_call_sid,state.customer_call_sid)):
                            hold(client,state,cfg,transfer["original_hold"])
                            clear(row.name)
                # Uncertain REST creation is deliberately never repeated.
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title="Voice transfer recovery requires reconciliation")
