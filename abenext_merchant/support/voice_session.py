"""Conference state storage. Only trusted server callbacks may populate sessions."""
import frappe
from abenext_merchant.support.voice_access import agent_access
from abenext_merchant.support.voice_conference import set_participant_hold, sid
from abenext_merchant.support.voice_conference_access import authorize

DOCTYPE = "Abenext Voice Session"

def install_schema():
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required", frappe.PermissionError)
    if frappe.db.exists("DocType", DOCTYPE):
        return
    fields = [{"fieldname": key, "label": key.replace("_"," ").title(), "fieldtype":"Data", "reqd":1}
              for key in ("root_call_sid","conference_sid","agent_call_sid","customer_call_sid","business_number","status")]
    fields[0]["unique"] = 1
    fields.append({"fieldname":"agent","label":"Agent","fieldtype":"Link","options":"User","reqd":1})
    frappe.get_doc({"doctype":"DocType","name":DOCTYPE,"module":"Abenext Merchant","custom":1,
        "autoname":"field:root_call_sid","fields":fields,"permissions":[{"role":"System Manager","read":1}]}).insert()

@frappe.whitelist(methods=["POST"])
def hold_customer(root_call_sid, hold):
    from twilio.rest import Client
    provider, cfg, _, _ = agent_access()
    root_call_sid = sid(root_call_sid,"CA")
    if hold not in (True, False, "true", "false"):
        frappe.throw("Invalid hold state")
    hold = hold is True or hold == "true"
    state = frappe.db.get_value(DOCTYPE, {"root_call_sid":root_call_sid,"agent":frappe.session.user},
        ["root_call_sid","conference_sid","agent_call_sid","customer_call_sid","business_number","status","agent"], as_dict=True)
    if not state:
        frappe.throw("Conference unavailable", frappe.PermissionError)
    client = Client(provider["account_sid"],provider["auth_token"])
    conference, customer = authorize(client,state)
    from abenext_merchant.support.voice_conference import audio_url
    participant = client.conferences(conference).participants(customer)
    kwargs = {"hold":hold}
    if hold:
        base = cfg.get("public_base_url","").rstrip("/")
        kwargs.update(hold_url=audio_url(base+"/api/method/abenext_merchant.support.voice_music.hold"),hold_method="POST")
    with frappe.cache().lock("aripay-transfer-"+root_call_sid,timeout=120,blocking_timeout=5):
        from abenext_merchant.support.voice_transfer_state import pending
        if pending(root_call_sid):
            frappe.throw("Finish or cancel the transfer before changing hold")
        from abenext_merchant.support.voice_conference_access import require_current
        require_current(state)
        authorize(client,state)
        result = participant.update(**kwargs)
    return {"hold":bool(result.hold)}

@frappe.whitelist()
def controls(agent_call_sid):
    from twilio.rest import Client
    provider,cfg,agent,numbers=agent_access()
    leg=sid(agent_call_sid,"CA")
    state=frappe.db.get_value(DOCTYPE,{"agent_call_sid":leg,"agent":frappe.session.user,"status":"active"},
        ["root_call_sid","conference_sid","agent_call_sid","customer_call_sid","business_number","status","agent"],as_dict=True)
    if not state or state.business_number not in numbers:
        return {"available":False}
    client=Client(provider["account_sid"],provider["auth_token"])
    conference,customer=authorize(client,state)
    targets=[user for user,a in cfg.get("agents",{}).items() if user!=frappe.session.user and a.get("enabled") is True and a.get("incoming") is True and state.business_number in a.get("numbers",[]) and frappe.db.get_value("User",user,"enabled")]
    return {"available":True,"root_call_sid":state.root_call_sid,"targets":targets,"held":bool(client.conferences(conference).participants(customer).fetch().hold)}


@frappe.whitelist(methods=["POST"])
def reconcile_disconnected(agent_call_sid):
    """Browser hint only; provider confirms termination for this agent's own session."""
    provider,_,_,_=agent_access()
    leg=sid(agent_call_sid,"CA")
    from .voice_history_events import reconcile_active_sessions
    return reconcile_active_sessions(provider,agent=frappe.session.user,agent_call_sid=leg)
