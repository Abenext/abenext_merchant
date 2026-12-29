"""Signed Twilio webhooks with explicit administrator-controlled live mode."""
from abenext_merchant.support.voice_conference import call_from
import frappe
from abenext_merchant.support.voice_settings import operational_settings
from abenext_merchant.support.voice_access import settings, identity
from abenext_merchant.support.voice_crm import normalize_number
from abenext_merchant.support.voice_numbers import verified_numbers

def conference_route_allowed(cfg, remote_number):
    """Optional pilot restriction; preserve legacy routing when not configured."""
    if "conference_pilot_numbers" not in cfg:
        return True
    allowed=cfg.get("conference_pilot_numbers")
    return isinstance(allowed,list) and bool(remote_number) and remote_number in allowed


def request_data(endpoint, module="voice_webhooks"):
    from twilio.request_validator import RequestValidator
    provider, cfg = settings()
    base = cfg.get("public_base_url", "").rstrip("/")
    from abenext_merchant.support.voice_security import valid_base
    if not valid_base(base):
        frappe.throw("Voice webhook unavailable", frappe.PermissionError)
    req = frappe.request
    if req.method != "POST" or req.query_string:
        frappe.throw("Invalid webhook", frappe.PermissionError)
    url = base + "/api/method/abenext_merchant.support." + module + "." + endpoint
    if not RequestValidator(provider["auth_token"]).validate(url, req.form, req.headers.get("X-Twilio-Signature", "")):
        frappe.throw("Invalid webhook signature", frappe.PermissionError)
    if req.form.get("AccountSid") != provider["account_sid"]:
        frappe.throw("Invalid account", frappe.PermissionError)
    return provider, cfg, req.form

def xml_response(response):
    from werkzeug.wrappers import Response
    return Response(str(response), content_type="application/xml; charset=utf-8")

@frappe.whitelist(allow_guest=True, methods=["POST"])
def outgoing():
    from twilio.twiml.voice_response import VoiceResponse
    provider, cfg, form = request_data("outgoing")
    response = VoiceResponse()
    caller = form.get("From", "")
    destination = normalize_number(form.get("To"))
    number = provider.get("business_number")
    selected = form.get("CallerId") or number
    user = next((user for user, agent in cfg.get("agents", {}).items()
        if caller == "client:" + identity(user)
        and agent.get("enabled") is True and agent.get("outgoing") is True
        and frappe.db.get_value("User", user, "enabled")
        and selected in agent.get("numbers", [])), None)
    from abenext_merchant.support.voice_presence import outgoing_denial
    if not user:
        denial = "agent_assignment_or_caller_id"
    elif selected not in verified_numbers(provider, cfg):
        denial = "caller_id_verification_failed"
    elif not destination:
        denial = "invalid_destination"
    elif cfg.get("live_calls") is not True and destination not in cfg.get("test_destinations", []):
        denial = "test_destination_not_authorized"
    else:
        denial = outgoing_denial(provider, user, form.get("VoiceDevice"), form.get("VoiceReservation"), form.get("CallSid"))
    if denial:
        # The caller hears a generic denial; managers can inspect a safe reason.
        # Do not log tokens, credentials, numbers or raw webhook payloads.
        from abenext_merchant.support.voice_conference import sid, call_from
        try:
            root = sid(form.get("CallSid"), "CA")
        except ValueError:
            root = "invalid"
        frappe.logger("abenext_voice", allow_site=True).error("Outgoing denied: %s; call=%s", denial, root)
        response.say("This call is not authorized.")
        response.hangup()
    elif cfg.get("conference_outgoing_enabled") is True and conference_route_allowed(cfg,destination):
        from abenext_merchant.support.voice_outgoing import begin,enabled
        if not enabled(cfg):
            response.say("Conference calling unavailable.")
            response.hangup()
        else:
            response=begin(provider,cfg,form.get("CallSid"),user,selected,destination)
    else:
        response.dial(destination, caller_id=selected, action=cfg["public_base_url"].rstrip("/")+"/api/method/abenext_merchant.support.voice_webhooks.outgoing_result",method="POST",timeout=operational_settings()["ring_timeout_seconds"],time_limit=operational_settings()["max_call_seconds"])
    return xml_response(response)

@frappe.whitelist(allow_guest=True, methods=["POST"])
def incoming():
    from twilio.twiml.voice_response import VoiceResponse
    provider, cfg, form = request_data("incoming")
    response = VoiceResponse()
    number = normalize_number(form.get("To"))
    if not number or number not in verified_numbers(provider, cfg) or (cfg.get("live_calls") is not True and normalize_number(form.get("From")) not in cfg.get("test_destinations", [])):
        response.reject()
        return xml_response(response)
    from abenext_merchant.support.voice_queue import incoming_policy
    decision = incoming_policy(provider,cfg,number)
    opts=operational_settings()
    pilot_allowed=conference_route_allowed(cfg,normalize_number(form.get("From")))
    if pilot_allowed and cfg.get("conference_incoming_enabled") is True and cfg.get("queue_dispatch_enabled") is True and opts["recording_enabled"] and opts["record_incoming"] and decision["action"] in ("Ring","Queue"):
        from abenext_merchant.support.voice_recording_policy import consent_prompt
        return xml_response(consent_prompt(cfg["public_base_url"].rstrip("/")+"/api/method/abenext_merchant.support.voice_webhooks.incoming_consent"))
    if decision["action"] == "Ring" and pilot_allowed and cfg.get("conference_incoming_enabled") is True and cfg.get("queue_dispatch_enabled") is True:
        from abenext_merchant.support.voice_queue_state import enqueue
        from abenext_merchant.support.voice_conference_dial import customer_wait_twiml
        root = form.get("CallSid")
        enqueue(provider,cfg,root,number)
        return xml_response(customer_wait_twiml(root,cfg))
    if decision["action"] == "Ring":
        dial = response.dial(action=cfg["public_base_url"].rstrip("/")+"/api/method/abenext_merchant.support.voice_webhooks.incoming_result",method="POST",timeout=operational_settings()["ring_timeout_seconds"],
                             time_limit=operational_settings()["max_call_seconds"])
        for user in decision["agents"][:10]:
            dial.client(identity(user))
    elif decision["action"] == "Busy Tone":
        _missed(form)
        response.reject(reason="busy")
    elif decision["action"] == "Disconnect":
        _missed(form)
        response.hangup()
    elif decision["action"]=="Queue" and cfg.get("queue_dispatch_enabled") is True:
        from abenext_merchant.support.voice_queue_state import enqueue
        from abenext_merchant.support.voice_conference_dial import customer_wait_twiml
        root = form.get("CallSid")
        enqueue(provider,cfg,root,number)
        return xml_response(customer_wait_twiml(root,cfg))
    else:
        # Fail closed until the durable queue dispatcher is installed and tested.
        _missed(form)
        response.say(operational_settings()["queue_timeout_announcement"])
        response.hangup()
    return xml_response(response)

@frappe.whitelist(allow_guest=True,methods=["POST"])
def incoming_result():
    from twilio.twiml.voice_response import VoiceResponse
    from abenext_merchant.support.voice_conference import sid
    provider,cfg,form=request_data("incoming_result")
    if form.get("DialCallSid"):
        frappe.enqueue("abenext_merchant.support.voice_history_events.capture",root_call_sid=sid(form.get("CallSid"),"CA"),leg_sid=sid(form.get("DialCallSid"),"CA"),direction="Incoming",outcome=form.get("DialCallStatus"),enqueue_after_commit=True)
    if form.get("DialCallStatus") in ("busy","no-answer","failed","canceled"):
        frappe.enqueue("abenext_merchant.support.voice_auto_task.process_event",root_call_sid=sid(form.get("CallSid"),"CA"),reason="Missed Call",enqueue_after_commit=True)
    response=VoiceResponse()
    response.hangup()
    return xml_response(response)

@frappe.whitelist(allow_guest=True,methods=["POST"])
def outgoing_result():
    from twilio.twiml.voice_response import VoiceResponse
    from abenext_merchant.support.voice_conference import sid
    provider,cfg,form=request_data("outgoing_result")
    if form.get("DialCallSid"):
        frappe.enqueue("abenext_merchant.support.voice_history_events.capture",root_call_sid=sid(form.get("CallSid"),"CA"),leg_sid=sid(form.get("DialCallSid"),"CA"),direction="Outgoing",outcome=form.get("DialCallStatus"),enqueue_after_commit=True)
    response=VoiceResponse()
    response.hangup()
    return xml_response(response)


def _missed(form):
    from abenext_merchant.support.voice_conference import sid
    frappe.enqueue("abenext_merchant.support.voice_auto_task.process_event",root_call_sid=sid(form.get("CallSid"),"CA"),reason="Missed Call",enqueue_after_commit=True)


@frappe.whitelist(allow_guest=True,methods=["POST"])
def incoming_consent():
    from twilio.rest import Client
    from twilio.twiml.voice_response import VoiceResponse
    from abenext_merchant.support.voice_conference import sid
    from abenext_merchant.support.voice_recording_consent import remember_customer
    from abenext_merchant.support.voice_queue_state import enqueue
    from abenext_merchant.support.voice_conference_dial import customer_wait_twiml
    provider,cfg,form=request_data("incoming_consent")
    root=sid(form.get("CallSid"),"CA")
    client=Client(provider["account_sid"],provider["auth_token"])
    call=client.calls(root).fetch()
    number=normalize_number(call.to)
    if call.account_sid!=provider["account_sid"] or call.direction!="inbound" or number not in verified_numbers(provider,cfg) or (cfg.get("live_calls") is not True and normalize_number(call_from(call)) not in cfg.get("test_destinations",[])):
        frappe.throw("Call identity mismatch",frappe.PermissionError)
    if cfg.get("conference_incoming_enabled") is not True or cfg.get("queue_dispatch_enabled") is not True or not conference_route_allowed(cfg,normalize_number(call_from(call))):
        response=VoiceResponse()
        response.hangup()
        return xml_response(response)
    remember_customer(provider,client,root,root,form.get("Digits")=="1")
    enqueue(provider,cfg,root,number)
    return xml_response(customer_wait_twiml(root,cfg))
