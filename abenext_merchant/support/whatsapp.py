"""Meta Cloud API signature verification and inbound message normalization.

This module is not a public webhook endpoint and makes no network requests.
"""
import hashlib
import hmac
import json
import re

from .routing import contact_key, event_key
from .media import metadata, label

MAX_BODY = 1024 * 1024
MENU = ({"id": "merchant_issue", "title": "Report an Issue"},
        {"id": "merchant_support", "title": "Talk to Support"})


def verify_challenge(mode, supplied_token, challenge, expected_token):
    if (mode != "subscribe" or not isinstance(expected_token, str) or not expected_token
            or not isinstance(supplied_token, str) or not isinstance(challenge, str)
            or not challenge or len(challenge) > 256
            or not hmac.compare_digest(supplied_token.encode(), expected_token.encode())):
        raise ValueError("Webhook verification failed")
    return challenge


def parse_webhook(raw, signature, secret, phone_number_id):
    if not isinstance(raw, bytes) or len(raw) > MAX_BODY:
        raise ValueError("Invalid webhook size")
    if not isinstance(secret, str) or not secret or not phone_number_id:
        raise ValueError("Provider is not configured")
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not isinstance(signature, str) or not re.fullmatch(r"sha256=[0-9a-f]{64}", signature) or not hmac.compare_digest(signature, expected):
        raise ValueError("Invalid webhook signature")
    payload = json.loads(raw)
    if not isinstance(payload, dict) or payload.get("object") != "whatsapp_business_account":
        raise ValueError("Unexpected webhook object")
    result = []
    seen = set()
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            if change.get("field") != "messages":
                continue
            value = change.get("value", {})
            if str(value.get("metadata", {}).get("phone_number_id", "")) != str(phone_number_id):
                raise ValueError("Unexpected business phone number")
            for message in value.get("messages", []):
                source = message.get("id")
                sender = contact_key("WhatsApp", message.get("from"))
                if not isinstance(source, str) or not source or len(source) > 512 or not sender:
                    raise ValueError("Invalid inbound message identity")
                key = event_key("WhatsApp", phone_number_id, source)
                if key in seen:
                    continue
                seen.add(key)
                timestamp = str(message.get("timestamp") or "")
                timestamp = int(timestamp) if re.fullmatch(r"[0-9]{1,12}", timestamp) else None
                kind = message.get("type")
                body = ""
                selection = ""
                if kind == "text":
                    body = str(message.get("text", {}).get("body") or "")[:8000]
                elif kind == "interactive":
                    interactive = message.get("interactive", {})
                    if interactive.get("type") == "button_reply":
                        selection = str(interactive.get("button_reply", {}).get("id") or "")[:512]
                    elif interactive.get("type") == "list_reply":
                        selection = str(interactive.get("list_reply", {}).get("id") or "")[:512]
                media = metadata(message)
                if media:
                    body = label(media["kind"], media["voice"]) + (": " + media["caption"] if media["caption"] else "")
                action = {"merchant_issue": "collect_issue", "merchant_support": "callback_request"}.get(selection)
                result.append({"source_id": source, "sender": sender, "kind": kind,
                               "body": body, "selection": selection, "action": action or "manual_review",
                               "reply_to": message.get("context", {}).get("id"),
                               "idempotency_key": key, "timestamp": timestamp, "phone_id": str(phone_number_id), "media": media})
    return result
