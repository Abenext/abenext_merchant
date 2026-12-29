"""Voice SDK access foundation; requires Twilio Python SDK and private configuration."""
import hashlib
import json
import os
import re
import stat
import frappe
from abenext_merchant.support.twilio_provider import config_dir, load_config
from abenext_merchant.support.voice_crm import normalize_number
from abenext_merchant.support.voice_numbers import verified_numbers

def settings():
    private = frappe.get_site_path("private")
    provider = load_config(private)
    folder = config_dir(private)
    fd = os.open(folder / "voice.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077 or info.st_size > 65536:
            raise ValueError("Unsafe voice configuration")
        cfg = json.load(stream)
    if not provider or cfg.get("enabled") is not True:
        raise ValueError("Voice disabled")
    if not re.fullmatch(r"SK[0-9a-fA-F]{32}", cfg.get("api_key_sid", "")) or not re.fullmatch(r"AP[0-9a-fA-F]{32}", cfg.get("application_sid", "")):
        raise ValueError("Invalid voice configuration")
    if not isinstance(cfg.get("api_key_secret"), str) or not cfg["api_key_secret"]:
        raise ValueError("Missing voice credentials")
    return provider, cfg

def identity(user):
    return "agent_" + hashlib.sha256(user.encode()).hexdigest()[:40]

def agent_access():
    user = frappe.session.user
    if user == "Guest" or not frappe.db.get_value("User", user, "enabled"):
        frappe.throw("Calling access denied", frappe.PermissionError)
    try:
        provider, cfg = settings()
        agent = cfg.get("agents", {}).get(user, {})
        verified = verified_numbers(provider, cfg)
        numbers = sorted({n for n in agent.get("numbers", []) if n in verified and normalize_number(n) == n})
        if agent.get("enabled") is not True or not numbers:
            raise ValueError("No assignment")
        return provider, cfg, agent, numbers
    except (OSError, ValueError, TypeError, AttributeError):
        frappe.throw("Voice configuration or agent assignment unavailable", frappe.PermissionError)

@frappe.whitelist()
def get_access_token():
    from twilio.jwt.access_token import AccessToken
    from twilio.jwt.access_token.grants import VoiceGrant
    provider, cfg, agent, numbers = agent_access()
    token = AccessToken(provider["account_sid"], cfg["api_key_sid"], cfg["api_key_secret"],
                        identity=identity(frappe.session.user), ttl=300)
    token.add_grant(VoiceGrant(outgoing_application_sid=cfg["application_sid"],
                               incoming_allow=agent.get("incoming") is True))
    encoded = token.to_jwt()
    frappe.local.response.setdefault("headers", {})["Cache-Control"] = "no-store, private"
    return {"token": encoded.decode() if isinstance(encoded, bytes) else encoded,
            "numbers": numbers, "expires_in": 300}

@frappe.whitelist()
def available():
    if frappe.session.user == "Guest":
        return {"enabled": False}
    try:
        agent_access()
    except frappe.PermissionError:
        return {"enabled": False}
    return {"enabled": True}

@frappe.whitelist(methods=["POST"])
def check_outgoing(destination, caller_id):
    """Read-only preflight; signed webhook and reservation remain authoritative."""
    provider, cfg, agent, numbers = agent_access()
    number = normalize_number(destination)
    if agent.get("outgoing") is not True:
        return {"allowed": False, "reason": "Outgoing calls are not enabled for your agent."}
    if caller_id not in numbers:
        return {"allowed": False, "reason": "Select an assigned calling number."}
    if not number:
        return {"allowed": False, "reason": "Enter a valid international phone number."}
    if cfg.get("live_calls") is not True and number not in cfg.get("test_destinations", []):
        return {"allowed": False, "reason": "Test mode: this destination is not an authorized test number."}
    return {"allowed": True, "destination": number}
