"""Read-only sender verification; never modify provider routes or activate traffic."""
import base64
import json
import re
from urllib.request import Request, build_opener
from .twilio_provider import NoRedirect, valid_config, NUMBER

SENDER = re.compile(r"XE[0-9a-fA-F]{32}")
STATES = {"CREATING", "ONLINE", "OFFLINE", "PENDING_VERIFICATION", "VERIFYING",
          "ONLINE:UPDATING", "TWILIO_REVIEW", "DRAFT", "STUBBED"}


def fetch_sender(provider, sender_sid):
    if not valid_config(provider) or not SENDER.fullmatch(sender_sid or ""):
        raise ValueError("Invalid provider or sender")
    auth = base64.b64encode((provider["account_sid"] + ":" + provider["auth_token"]).encode()).decode()
    req = Request("https://messaging.twilio.com/v2/Channels/Senders/" + sender_sid,
                  headers={"Authorization": "Basic " + auth, "Accept": "application/json"}, method="GET")
    with build_opener(NoRedirect()).open(req, timeout=12) as response:
        raw = response.read(262145)
        if len(raw) > 262144:
            raise ValueError("Provider response too large")
        return json.loads(raw)


def inspect(provider, number, sender_sid, fetch=fetch_sender):
    result = {"verified": False, "status": "NOT_CONFIGURED", "voice_application_configured": False}
    if not NUMBER.fullmatch(number or "") or not SENDER.fullmatch(sender_sid or ""):
        return result
    if not valid_config(provider):
        return dict(result, status="ACCOUNT_NOT_CONFIGURED")
    try:
        sender = fetch(provider, sender_sid)
        if not isinstance(sender, dict) or sender.get("sid") != sender_sid or sender.get("sender_id") != "whatsapp:" + number:
            return dict(result, status="SENDER_MISMATCH")
        if sender.get("account_sid", provider["account_sid"]) != provider["account_sid"]:
            return dict(result, status="SENDER_MISMATCH")
        state = sender.get("status")
        configuration = sender.get("configuration") or {}
        voice_sid = configuration.get("voice_application_sid", "")
        return dict(result, verified=state == "ONLINE",
                    status=state if isinstance(state, str) and state in STATES else "UNKNOWN",
                    voice_application_configured=bool(isinstance(voice_sid, str) and re.fullmatch(r"AP[0-9a-fA-F]{32}", voice_sid)))
    except Exception:
        return dict(result, status="PROVIDER_LOOKUP_FAILED")
