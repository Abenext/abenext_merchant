"""Recording policy helpers; not an activation endpoint."""
from abenext_merchant.support.voice_settings import operational_settings

def allowed(direction, customer_consent=False, agent_consent=False):
    if direction not in ("Incoming","Outgoing"):
        return False
    opts=operational_settings()
    return bool(opts["recording_enabled"] and opts["record_"+direction.lower()] and customer_consent is True and agent_consent is True)

def consent_prompt(action_url):
    from twilio.twiml.voice_response import VoiceResponse, Gather
    opts=operational_settings()
    response=VoiceResponse()
    gather=Gather(input="dtmf",num_digits=1,timeout=8,action=action_url,method="POST",action_on_empty_result=True)
    gather.say(opts["recording_consent_announcement"])
    response.append(gather)
    return response

def consent_granted(form):
    # Caller must authenticate the webhook and verify the customer leg before use.
    return form.get("Digits")=="1"
