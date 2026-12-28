"""Internal conference primitives. Not exposed as RPCs until ownership and state checks exist."""
import re
from urllib.parse import urlsplit

def sid(value, prefix):
    if not isinstance(value, str) or not re.fullmatch(prefix + r"[0-9a-fA-F]{32}", value):
        raise ValueError("Invalid provider identifier")
    return value

def call_from(call):
    """Twilio v9 CallInstance uses _from; older SDKs expose from_."""
    if hasattr(call, "_from"):
        return call._from
    return getattr(call, "from_", None)


def audio_url(value):
    parts = urlsplit(value or "")
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.fragment:
        raise ValueError("HTTPS audio URL required")
    return value

def conference_twiml(call_sid, wait_url, recording_consent=False, agent=False):
    from twilio.twiml.voice_response import VoiceResponse
    name = "aripay-" + sid(call_sid, "CA")
    response = VoiceResponse()
    dial = response.dial()
    dial.conference(name, start_conference_on_enter=bool(agent),
                    end_conference_on_exit=False, beep="false",
                    wait_url=audio_url(wait_url), wait_method="GET",
                    record="record-from-start" if recording_consent else "do-not-record")
    return str(response)

def set_participant_hold(client, conference_sid, participant_sid, hold, hold_url=None):
    """Caller must verify agent ownership, participant membership and active state."""
    if not isinstance(hold, bool):
        raise ValueError("Invalid hold state")
    participant = client.conferences(sid(conference_sid, "CF")).participants(sid(participant_sid, "CA"))
    kwargs = {"hold": hold}
    if hold:
        kwargs.update(hold_url=audio_url(hold_url), hold_method="GET")
    return participant.update(**kwargs)

def invite_agent(client, conference_sid, caller_id, agent_identity):
    """Caller must authorize target agent and caller ID, and persist transfer state."""
    if not re.fullmatch(r"agent_[0-9a-f]{40}", agent_identity or ""):
        raise ValueError("Invalid agent identity")
    if not re.fullmatch(r"\+[1-9][0-9]{7,14}", caller_id or ""):
        raise ValueError("Invalid caller ID")
    return client.conferences(sid(conference_sid, "CF")).participants.create(
        from_=caller_id, to="client:" + agent_identity, beep="false",
        start_conference_on_enter=True, end_conference_on_exit=False, timeout=25)

def remove_participant(client, conference_sid, participant_sid):
    """Caller must verify ownership and successful transfer before removing agent."""
    return client.conferences(sid(conference_sid, "CF")).participants(sid(participant_sid, "CA")).delete()
