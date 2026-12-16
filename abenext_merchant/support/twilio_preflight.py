"""Read-only deployment preflight for a dedicated Twilio pilot number."""
from .twilio_provider import load_config, verify, get_json
from .twilio_pilot import configured, callback


def inspect_routes(c, fetch=get_json):
    """Return only booleans and sanitized status codes; never change routing."""
    records = {}

    def capture(path, cfg):
        record = fetch(path, cfg)
        records[path] = record
        return record

    result = verify(c, capture)
    result.update(voice_pilot_configured=False, sms_pilot_configured=False,
                  whatsapp_sender_configured=False, voice_app_route_verified=False,
                  incoming_voice_route_verified=False, incoming_sms_route_verified=False,
                  whatsapp_route_verified=False, live_delivery_verified=False)
    if not result["number_verified"]:
        return result
    try:
        for channel, key in (("voice", "voice_pilot_configured"),
                             ("sms", "sms_pilot_configured"),
                             ("whatsapp", "whatsapp_sender_configured")):
            result[key] = bool(configured(c, channel))
        number = records[c["account_sid"] + "/IncomingPhoneNumbers/" + c["phone_number_sid"]]
        if result["sms_pilot_configured"] and result["sms_capable"]:
            result["incoming_sms_route_verified"] = bool(
                not number.get("sms_application_sid")
                and number.get("sms_url") == callback(c, "message")
                and number.get("sms_method") == "POST")
        if result["voice_pilot_configured"] and result["voice_capable"]:
            app = fetch(c["account_sid"] + "/Applications/" + c["twiml_app_sid"], c)
            result["voice_app_route_verified"] = bool(
                app.get("account_sid") == c["account_sid"]
                and app.get("sid") == c["twiml_app_sid"]
                and app.get("voice_url") == callback(c, "voice")
                and app.get("voice_method") == "POST")
            app_sid = number.get("voice_application_sid")
            result["incoming_voice_route_verified"] = bool(
                not number.get("trunk_sid") and (
                    (app_sid == c["twiml_app_sid"] and result["voice_app_route_verified"])
                    or (not app_sid and number.get("voice_url") == callback(c, "voice")
                        and number.get("voice_method") == "POST")))
    except Exception:
        result["routing_error"] = "provider_route_unavailable_or_invalid"
    return result


def status():
    """Administrator-only Bench diagnostic; no credentials or numbers returned."""
    import frappe
    if frappe.session.user != "Administrator":
        raise PermissionError("Administrator required")
    from .twilio_api import binding, enabled
    try:
        c = load_config(frappe.get_site_path("private"))
        result = inspect_routes(c)
    except (OSError, ValueError, TypeError):
        return {"configured": False, "error": "credential_file_unavailable_or_unsafe"}
    result["operator_merchant_match"] = False
    if result.get("number_verified") and c.get("test_user"):
        try:
            result["operator_merchant_match"] = bool(binding(c, c["test_user"], True))
        except Exception:
            result["binding_error"] = "operator_merchant_check_failed"
    result["channel_flags"] = {channel: enabled(channel) for channel in
                               ("voice", "sms", "whatsapp", "recording", "media",
                                "support_menu", "bot", "tasks", "notifications")}
    # Static routing checks cannot establish end-to-end delivery or sender approval.
    return result
