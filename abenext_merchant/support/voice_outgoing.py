"""Opt-in outbound conference orchestration.

The agent enters a named conference first. A worker creates exactly one
customer REST call with a signed TwiML endpoint. Ambiguous creation is never
retried automatically. This feature is disabled unless explicitly configured.
"""
import frappe
from abenext_merchant.support.voice_conference import sid, audio_url
from abenext_merchant.support.voice_access import settings, identity
from abenext_merchant.support.voice_numbers import verified_numbers
from abenext_merchant.support.voice_settings import operational_settings
from abenext_merchant.support.voice_outgoing_policy import (
    TERMINAL, customer_matches, agent_matches, conference_matches, consent_decision,
)

DOCTYPE = "Abenext Outgoing Conference"


def install_schema():
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required", frappe.PermissionError)
    if frappe.db.exists("DocType", DOCTYPE):
        return
    fields = [{"fieldname": key, "label": key.replace("_", " ").title(), "fieldtype": "Data"}
              for key in ("root_call_sid", "business_number", "destination", "status", "customer_call_sid", "conference_sid")]
    fields[0].update(unique=1, reqd=1)
    fields[4]["unique"] = 1
    fields.append({"fieldname":"agent","label":"Agent","fieldtype":"Link","options":"User","reqd":1})
    frappe.get_doc({"doctype":"DocType","name":DOCTYPE,"module":"Abenext Merchant","custom":1,
                    "autoname":"field:root_call_sid","fields":fields,
                    "permissions":[{"role":"System Manager","read":1}]}).insert()


def enabled(cfg):
    return cfg.get("conference_outgoing_enabled") is True and frappe.db.exists("DocType", DOCTYPE)


def authorized(provider, cfg, row):
    agent = cfg.get("agents", {}).get(row.agent, {})
    return (enabled(cfg) and agent.get("enabled") is True and agent.get("outgoing") is True
            and frappe.db.get_value("User", row.agent, "enabled")
            and row.business_number in agent.get("numbers", [])
            and row.business_number in verified_numbers(provider, cfg)
            and (cfg.get("live_calls") is True or row.destination in cfg.get("test_destinations", [])))


def endpoint(cfg, method):
    return audio_url(cfg["public_base_url"].rstrip("/")+"/api/method/abenext_merchant.support.voice_outgoing."+method)


def lock(root):
    return frappe.cache().lock("aripay-outgoing-"+root, timeout=120, blocking_timeout=5)


def begin(provider, cfg, root, user, number, destination):
    from twilio.twiml.voice_response import VoiceResponse
    root = sid(root, "CA")
    with lock(root):
        row = frappe.db.get_value(DOCTYPE, root, ["agent","business_number","destination","status"], as_dict=True)
        if row:
            if (row.agent,row.business_number,row.destination)!=(user,number,destination) or row.status in ("Ended","Failed"):
                raise ValueError("Outgoing conference mismatch")
        else:
            frappe.get_doc(dict(doctype=DOCTYPE,root_call_sid=root,agent=user,business_number=number,
                                destination=destination,status="Waiting")).insert(ignore_permissions=True)
            frappe.db.commit()
    response=VoiceResponse()
    response.dial(time_limit=operational_settings()["max_call_seconds"]).conference(
        "aripay-"+root,start_conference_on_enter=False,end_conference_on_exit=False,beep="false",
        wait_url=audio_url(cfg["public_base_url"].rstrip("/")+"/api/method/abenext_merchant.support.voice_music.queue"),
        wait_method="POST",status_callback=endpoint(cfg,"conference_event"),
        status_callback_method="POST",status_callback_event="start end join leave")
    return response


@frappe.whitelist(allow_guest=True, methods=["POST"])
def conference_event():
    from abenext_merchant.support.voice_webhooks import request_data
    from abenext_merchant.support.voice_provider_busy import make_client
    provider,cfg,form=request_data("conference_event",module="voice_outgoing")
    if not enabled(cfg):
        return {"status":"Disabled"}
    name=form.get("FriendlyName","")
    if not name.startswith("aripay-"):
        return {"status":"Ignored"}
    root=sid(name[len("aripay-"):],"CA")
    cf=sid(form.get("ConferenceSid"),"CF")
    if not conference_matches(make_client(provider).conferences(cf).fetch(),provider["account_sid"],root):
        frappe.throw("Conference mismatch",frappe.PermissionError)
    with lock(root):
        row=frappe.db.get_value(DOCTYPE,root,["conference_sid","status"],as_dict=True)
        if not row or row.conference_sid not in (None,"",cf):
            return {"status":"Ignored"}
        frappe.db.set_value(DOCTYPE,root,"conference_sid",cf)
        frappe.enqueue("abenext_merchant.support.voice_outgoing.process",root=root,enqueue_after_commit=True)
    return {"status":"Accepted"}


def process(root):
    from abenext_merchant.support.voice_provider_busy import make_client
    from abenext_merchant.support.voice_session_events import register
    provider,cfg=settings()
    if not enabled(cfg):
        return
    root=sid(root,"CA")
    with lock(root):
        row=frappe.get_doc(DOCTYPE,root)
        if row.status in ("Ended","Failed") or not row.conference_sid:
            return
        client=make_client(provider)
        cf=client.conferences(sid(row.conference_sid,"CF")).fetch()
        agent=client.calls(root).fetch()
        if not conference_matches(cf,provider["account_sid"],root) or not agent_matches(agent,provider["account_sid"],root,"client:"+identity(row.agent)):
            raise ValueError("Outgoing agent or conference mismatch")
        if cf.status=="completed":
            # Persist terminal history even if the original agent was transferred.
            if row.customer_call_sid:
                from abenext_merchant.support.voice_outgoing import capture
                capture(client,provider,row,cf)
            else:
                frappe.db.set_value(DOCTYPE,root,"status","Ended")
                frappe.db.commit()
            return
        if row.status=="Waiting":
            if agent.status in TERMINAL:
                frappe.db.set_value(DOCTYPE,root,"status","Ended")
                frappe.db.commit()
                return
            if not authorized(provider,cfg,row):
                return
            members=client.conferences(cf.sid).participants.list()
            if agent.status!="in-progress" or not any(p.call_sid==root for p in members):
                return
            # Commit intent before REST create. An uncertain result cannot redial.
            frappe.db.set_value(DOCTYPE,root,"status","Dialing")
            frappe.db.commit()
            call=client.calls.create(from_=row.business_number,to=row.destination,
                url=endpoint(cfg,"customer_answer"),method="POST",
                status_callback=endpoint(cfg,"customer_event"),status_callback_method="POST",
                status_callback_event=["initiated","answered","completed"],
                timeout=operational_settings()["ring_timeout_seconds"],
                time_limit=operational_settings()["max_call_seconds"])
            frappe.db.set_value(DOCTYPE,root,{"customer_call_sid":sid(call.sid,"CA"),"status":"Invited"})
            frappe.db.commit()
            return
        if not row.customer_call_sid:
            return
        leg=client.calls(sid(row.customer_call_sid,"CA")).fetch()
        if not customer_matches(leg,provider["account_sid"],row.customer_call_sid,row.business_number,row.destination):
            raise ValueError("Outgoing customer mismatch")
        if leg.status in TERMINAL:
            # Complete only the verified conference belonging to this root.
            if cf.status in ("init","in-progress"):
                client.conferences(cf.sid).update(status="completed")
            return
        if row.status=="Invited" and cf.status=="in-progress":
            members=client.conferences(cf.sid).participants.list()
            if all(any(p.call_sid==s and p.status=="connected" for p in members) for s in (root,leg.sid)):
                register(client,provider,cfg,root,cf.sid,root,leg.sid,row.agent,row.business_number)
                frappe.db.set_value(DOCTYPE,root,"status","Connected")
                frappe.db.commit()


def customer_context(endpoint_name):
    from abenext_merchant.support.voice_webhooks import request_data
    from abenext_merchant.support.voice_provider_busy import make_client
    provider,cfg,form=request_data(endpoint_name,module="voice_outgoing")
    leg=sid(form.get("CallSid"),"CA")
    if not enabled(cfg):
        frappe.throw("Outgoing conference unavailable",frappe.PermissionError)
    # REST response must first persist the unique customer leg. Never infer
    # ownership solely from a phone number or a browser-supplied parent SID.
    root=frappe.db.get_value(DOCTYPE,{"customer_call_sid":leg},"name")
    if not root:
        frappe.throw("Customer leg not registered",frappe.PermissionError)
    row=frappe.get_doc(DOCTYPE,root)
    client=make_client(provider)
    if not customer_matches(client.calls(leg).fetch(),provider["account_sid"],leg,row.business_number,row.destination):
        frappe.throw("Customer identity mismatch",frappe.PermissionError)
    return provider,cfg,form,row,client


def customer_twiml(cfg,row):
    from twilio.twiml.voice_response import VoiceResponse
    response=VoiceResponse()
    response.dial(time_limit=operational_settings()["max_call_seconds"]).conference(
        "aripay-"+sid(row.root_call_sid,"CA"),start_conference_on_enter=True,
        end_conference_on_exit=True,beep="false",record="do-not-record")
    return response


@frappe.whitelist(allow_guest=True, methods=["POST"])
def customer_answer():
    from abenext_merchant.support.voice_webhooks import xml_response
    from abenext_merchant.support.voice_recording_policy import consent_prompt
    from twilio.twiml.voice_response import VoiceResponse
    provider,cfg,form,row,client=customer_context("customer_answer")
    if not authorized(provider,cfg,row) or row.status not in ("Invited","Connected") or client.calls(row.root_call_sid).fetch().status!="in-progress":
        response=VoiceResponse();response.hangup()
        return xml_response(response)
    opts=operational_settings()
    if opts["recording_enabled"] and opts["record_outgoing"]:
        return xml_response(consent_prompt(endpoint(cfg,"customer_consent")))
    return xml_response(customer_twiml(cfg,row))


@frappe.whitelist(allow_guest=True, methods=["POST"])
def customer_consent():
    from abenext_merchant.support.voice_webhooks import xml_response
    from abenext_merchant.support.voice_recording_consent import remember_outgoing_customer
    from twilio.twiml.voice_response import VoiceResponse
    provider,cfg,form,row,client=customer_context("customer_consent")
    if not authorized(provider,cfg,row) or row.status not in ("Invited","Connected") or client.calls(row.root_call_sid).fetch().status!="in-progress":
        response=VoiceResponse();response.hangup()
        return xml_response(response)
    remember_outgoing_customer(provider,client,row,consent_decision(form.get("Digits")))
    return xml_response(customer_twiml(cfg,row))


@frappe.whitelist(allow_guest=True, methods=["POST"])
def customer_event():
    provider,cfg,form,row,client=customer_context("customer_event")
    frappe.enqueue("abenext_merchant.support.voice_outgoing.process",root=row.root_call_sid,enqueue_after_commit=True)
    return {"status":"Accepted"}


def capture(client,provider,row,cf):
    from abenext_merchant.support.voice_history import DOCTYPE as HISTORY
    from abenext_merchant.support.voice_session import DOCTYPE as SESSION
    leg=client.calls(sid(row.customer_call_sid,"CA")).fetch()
    if not customer_matches(leg,provider["account_sid"],row.customer_call_sid,row.business_number,row.destination) or leg.status not in TERMINAL:
        return
    root=row.root_call_sid
    with frappe.cache().lock("aripay-history-"+root,timeout=60,blocking_timeout=5):
        if not frappe.db.exists(HISTORY,root):
            original=frappe.session.user
            try:
                frappe.set_user(row.agent)
                from abenext_merchant.support.voice_voicemail_management import merchant_matches
                matches=merchant_matches(row.destination)
            finally:
                frappe.set_user(original)
            started=leg.start_time
            if started and started.tzinfo:
                from zoneinfo import ZoneInfo
                from frappe.utils import get_system_timezone
                started=started.astimezone(ZoneInfo(get_system_timezone())).replace(tzinfo=None)
            frappe.get_doc(dict(doctype=HISTORY,call_sid=root,agent=row.agent,direction="Outgoing",
                master_data=matches[0].name if len(matches)==1 else None,customer_number=row.destination,
                business_number=row.business_number,call_status=leg.status,started_at=started or frappe.utils.now_datetime(),
                duration_seconds=int(leg.duration or 0),review_status="Pending")).insert(ignore_permissions=True)
        session=frappe.db.get_value(SESSION,root,["consented_recording_sid","conference_sid"],as_dict=True)
        if session and session.conference_sid==cf.sid and session.consented_recording_sid:
            rec=client.conferences(cf.sid).recordings(sid(session.consented_recording_sid,"RE")).fetch()
            if rec.account_sid!=provider["account_sid"] or rec.conference_sid!=cf.sid:
                raise ValueError("Recording mismatch")
            if rec.status=="completed":
                frappe.db.set_value(HISTORY,root,{"recording_sid":rec.sid,"recording_status":"completed","recording_consent":1})
            elif rec.status not in ("absent","failed"):
                frappe.db.commit()
                return
        if session:
            frappe.db.set_value(SESSION,root,"status","completed")
        frappe.db.set_value(DOCTYPE,root,"status","Ended")
        frappe.db.commit()


def reconcile():
    try:
        _,cfg=settings()
    except (OSError,ValueError):
        return
    if not enabled(cfg):
        return
    for row in frappe.get_all(DOCTYPE,filters={"status":["not in",["Ended","Failed"]]},fields=["name"],order_by="modified asc",limit_page_length=100):
        try:
            process(row.name)
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title="Outgoing conference reconciliation required")
