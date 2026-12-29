"""Internal conference dialing; not enabled in production webhooks yet."""
from abenext_merchant.support.voice_conference import call_from
from abenext_merchant.support.voice_conference import sid, audio_url
from abenext_merchant.support.voice_crm import normalize_number
from abenext_merchant.support.voice_access import identity
from abenext_merchant.support.voice_numbers import verified_numbers
import frappe

def dial_customer(client, provider, cfg, root_call_sid, user, destination, business_number):
    root = sid(root_call_sid,"CA")
    destination = normalize_number(destination)
    assignment = cfg.get("agents",{}).get(user,{})
    if not destination or assignment.get("enabled") is not True or assignment.get("outgoing") is not True or not frappe.db.get_value("User",user,"enabled"):
        raise ValueError("Call not authorized")
    if business_number not in assignment.get("numbers",[]) or business_number not in verified_numbers(provider,cfg):
        raise ValueError("Caller ID not authorized")
    if cfg.get("live_calls") is not True and destination not in cfg.get("test_destinations",[]):
        raise ValueError("Destination not authorized")
    leg = client.calls(root).fetch()
    if leg.account_sid != provider["account_sid"] or call_from(leg) != "client:"+identity(user):
        raise ValueError("Root call identity mismatch")
    from abenext_merchant.support.voice_settings import operational_settings
    return client.conferences("aripay-"+root).participants.create(
        from_=business_number,to=destination,beep="false",
        start_conference_on_enter=True,end_conference_on_exit=True,timeout=operational_settings()["ring_timeout_seconds"])

def agent_twiml(root_call_sid, wait_url):
    from twilio.twiml.voice_response import VoiceResponse
    response = VoiceResponse()
    from abenext_merchant.support.voice_settings import operational_settings
    response.dial(time_limit=operational_settings()["max_call_seconds"]).conference("aripay-"+sid(root_call_sid,"CA"),
        start_conference_on_enter=True,end_conference_on_exit=False,
        wait_url=audio_url(wait_url),wait_method="POST",beep="false")
    return response

def incoming_candidates(provider, cfg, business_number):
    if business_number not in verified_numbers(provider,cfg):
        return []
    return [user for user, assignment in cfg.get("agents",{}).items()
        if assignment.get("enabled") is True and assignment.get("incoming") is True
        and business_number in assignment.get("numbers",[])
        and frappe.db.get_value("User",user,"enabled")]

def customer_wait_twiml(root_call_sid, cfg):
    from twilio.twiml.voice_response import VoiceResponse
    response = VoiceResponse()
    from abenext_merchant.support.voice_settings import operational_settings
    base = cfg.get("public_base_url","").rstrip("/")
    wait_url = audio_url(base+"/api/method/abenext_merchant.support.voice_music.queue")
    # Dial timeLimit bounds the whole conference leg, not just queue waiting.
    response.dial(time_limit=operational_settings()["max_call_seconds"]).conference("aripay-"+sid(root_call_sid,"CA"),
        start_conference_on_enter=False,end_conference_on_exit=True,
        wait_url=wait_url,wait_method="POST",beep="false",
        status_callback=audio_url(base+"/api/method/abenext_merchant.support.voice_queue_events.conference_join"),
        status_callback_method="POST",status_callback_event="join")
    return response

def invite_incoming_agent(client, provider, cfg, root_call_sid, conference_sid, business_number, user):
    from abenext_merchant.support.voice_conference import invite_agent
    root = sid(root_call_sid,"CA")
    cf = sid(conference_sid,"CF")
    if user not in incoming_candidates(provider,cfg,business_number):
        raise ValueError("Agent unavailable")
    conference = client.conferences(cf).fetch()
    if conference.account_sid != provider["account_sid"] or conference.friendly_name != "aripay-"+root:
        raise ValueError("Conference mismatch")
    from abenext_merchant.support.voice_settings import operational_settings
    callback = audio_url(cfg.get("public_base_url","").rstrip("/")+"/api/method/abenext_merchant.support.voice_queue_events.invitation")
    customer=client.calls(root).fetch()
    caller=normalize_number(call_from(customer))
    if customer.sid!=root or customer.account_sid!=provider["account_sid"] or customer.direction!="inbound" or normalize_number(customer.to)!=business_number:
        raise ValueError("Incoming customer identity mismatch")
    # Client invitation displays the verified original inbound caller ID.
    return client.conferences(cf).participants.create(
        from_=caller or business_number,to="client:"+identity(user),beep="false",
        start_conference_on_enter=True,end_conference_on_exit=False,
        timeout=operational_settings()["ring_timeout_seconds"],
        status_callback=callback,status_callback_method="POST",
        status_callback_event=["answered","completed"])
