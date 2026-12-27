"""Verify assigned business numbers against the configured Twilio account."""
import re
from abenext_merchant.support.twilio_provider import verify
from abenext_merchant.support.voice_crm import normalize_number

def verified_numbers(provider, cfg):
    candidates = dict(cfg.get("business_numbers", {}))
    if provider.get("business_number") and provider.get("phone_number_sid"):
        candidates[provider["business_number"]] = provider["phone_number_sid"]
    result = set()
    for number, sid in candidates.items():
        if not isinstance(number, str) or normalize_number(number) != number:
            continue
        if not isinstance(sid, str) or not re.fullmatch(r"PN[0-9a-fA-F]{32}", sid):
            continue
        candidate = dict(provider, business_number=number, phone_number_sid=sid)
        if verify(candidate).get("voice_capable") is True:
            result.add(number)
    return result
