"""Explicit agent consent and verified conference recording controls."""
import frappe
from abenext_merchant.support.voice_access import agent_access
from abenext_merchant.support.voice_conference import sid
from abenext_merchant.support.voice_conference_access import authorize
from abenext_merchant.support.voice_recording_consent import eligible
from abenext_merchant.support.voice_session import DOCTYPE

def context(root_call_sid):
    from twilio.rest import Client
    provider,cfg,agent,numbers=agent_access()
    root=sid(root_call_sid,"CA")
    state=frappe.db.get_value(DOCTYPE,{"root_call_sid":root,"agent":frappe.session.user,"status":"active"},["root_call_sid","conference_sid","agent_call_sid","customer_call_sid","business_number","status","agent"],as_dict=True)
    if not state or state.business_number not in numbers:
        frappe.throw("Conference unavailable",frappe.PermissionError)
    client=Client(provider["account_sid"],provider["auth_token"])
    conference,customer=authorize(client,state)
    return provider,client,state,conference

# Versioned, per-user opt-in. No account-wide or implicit consent.
PREFERENCE_KEY="abenext_voice_auto_record_consent_v1"

def preference_lock():
    return frappe.cache().lock("abenext-auto-record-preference:"+frappe.session.user,timeout=120,blocking_timeout=5)

def saved_preference():
    # Read only this user's row, never inherited global defaults.
    values=frappe.get_all("DefaultValue",filters={"parent":frappe.session.user,"defkey":PREFERENCE_KEY},pluck="defvalue",limit_page_length=2)
    return values==["granted"]

@frappe.whitelist(methods=["POST"])
def preference():
    agent_access()
    from abenext_merchant.support.voice_settings import operational_settings
    return {"consented":saved_preference(),"policy_enabled":operational_settings()["recording_enabled"]}

@frappe.whitelist(methods=["POST"])
def set_preference(consent):
    agent_access()
    if consent not in ("true","false"):
        frappe.throw("Explicit recording preference required")
    from frappe.defaults import set_user_default
    with preference_lock():
        set_user_default(PREFERENCE_KEY,"granted" if consent=="true" else "denied",user=frappe.session.user)
        frappe.db.commit()
    return preference()

@frappe.whitelist(methods=["POST"])
def start_automatic(root_call_sid):
    agent_access()
    with preference_lock():
        if not saved_preference():
            return {"status":"Not consented"}
        return _start(root_call_sid,True)

@frappe.whitelist(methods=["POST"])
def start(root_call_sid,agent_consent):
    return _start(root_call_sid,agent_consent)

def _start(root_call_sid,agent_consent):
    provider,client,state,conference=context(root_call_sid)
    if agent_consent not in (True,"true"):
        frappe.throw("Explicit agent consent required")
    root=client.calls(state.root_call_sid).fetch()
    if root.account_sid!=provider["account_sid"]:
        frappe.throw("Recording consent unavailable",frappe.PermissionError)
    direction="Incoming"
    from abenext_merchant.support.voice_outgoing import DOCTYPE as OUTGOING
    if frappe.db.exists("DocType",OUTGOING):
        outbound=frappe.db.get_value(OUTGOING,state.root_call_sid,["customer_call_sid","conference_sid","status"],as_dict=True)
        if outbound:
            if outbound.customer_call_sid!=state.customer_call_sid or outbound.conference_sid!=conference or outbound.status!="Connected":
                frappe.throw("Outgoing conference mismatch",frappe.PermissionError)
            direction="Outgoing"
    if root.direction!="inbound" or not eligible(state,direction,True):
        frappe.throw("Recording consent unavailable",frappe.PermissionError)
    with frappe.cache().lock("aripay-recording-"+conference,timeout=60,blocking_timeout=5):
        from abenext_merchant.support.voice_transfer_state import pending
        if pending(state.root_call_sid):
            frappe.throw("Recording unavailable during transfer")
        # Recheck ownership after acquiring the recording lock.
        from abenext_merchant.support.voice_conference_access import require_current
        require_current(state)
        authorize(client,state)
        if not eligible(state,direction,True):
            frappe.throw("Recording consent unavailable",frappe.PermissionError)
        recordings=client.conferences(conference).recordings
        if recordings.list(limit=1):
            frappe.throw("A recording already exists for this conference")
        rec=recordings.create()
        frappe.db.set_value(DOCTYPE,state.root_call_sid,"consented_recording_sid",sid(rec.sid,"RE"))
        frappe.db.commit()
        return {"recording_sid":sid(rec.sid,"RE"),"status":rec.status}

@frappe.whitelist(methods=["POST"])
def stop(root_call_sid):
    provider,client,state,conference=context(root_call_sid)
    with frappe.cache().lock("aripay-recording-"+conference,timeout=60,blocking_timeout=5):
        from abenext_merchant.support.voice_conference_access import require_current
        require_current(state)
        authorize(client,state)
        for rec in client.conferences(conference).recordings.list(limit=20):
            if rec.account_sid==provider["account_sid"] and rec.status in ("in-progress","paused"):
                client.conferences(conference).recordings(rec.sid).update(status="stopped")
    return {"status":"Stopped"}
