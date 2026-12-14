"""Opt-in Frappe webhook ingress; no outbound calls or task writes."""
from .inbox import signed_events, open_store, store_events
from .whatsapp import verify_challenge, MAX_BODY
from .chat_store import bind_messages, registered_number
from .incoming_calls import ingest as ingest_incoming
import json
from .call_signals import normalize as normalize_calls, store as store_calls

import frappe
from werkzeug.wrappers import Response


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def receive(**kwargs):
    # Explicit independent gate: disabled even if credentials are configured.
    if frappe.conf.get("merchant_whatsapp_ingress_enabled") not in (1, "1", True):
        return Response("Not configured", status=404, content_type="text/plain")
    req = frappe.request
    if req.method == "GET":
        try:
            challenge = verify_challenge(req.args.get("hub.mode"), req.args.get("hub.verify_token"),
                                         req.args.get("hub.challenge"),
                                         frappe.conf.get("merchant_whatsapp_verify_token"))
        except ValueError:
            return Response("Forbidden", status=403, content_type="text/plain")
        return Response(challenge, content_type="text/plain")
    if req.content_length is None or req.content_length > MAX_BODY:
        return Response("Invalid request size", status=413, content_type="text/plain")
    try:
        events = signed_events(req.get_data(cache=True), req.headers.get("X-Hub-Signature-256"),
                               frappe.conf.get("merchant_whatsapp_app_secret"),
                               frappe.conf.get("merchant_whatsapp_phone_number_id"))
    except (ValueError, TypeError, AttributeError, KeyError):
        return Response("Invalid webhook", status=400, content_type="text/plain")
    # Return success only after durable commit. Failures propagate for provider retry.
    # Bind verified inbound messages once, at reception; never reassign old history.
    merchants=frappe.get_all("Master Data", fields=["name", "cell_number", "business_phone_number"])
    bind_messages(events, merchants)
    db = open_store(frappe.get_site_path("private"))
    try:
        store_events(db, events)
        if frappe.conf.get("merchant_whatsapp_call_signaling_enabled") in (1,"1",True):
            store_calls(db, normalize_calls(json.loads(req.get_data(cache=True)),
                                            frappe.conf.get("merchant_whatsapp_phone_number_id")))
        if frappe.conf.get("merchant_whatsapp_call_incoming_enabled") in (1,"1",True):
            test=registered_number(frappe.conf.get("merchant_whatsapp_call_test_recipient"))
            if test:
                ingest_incoming(db,json.loads(req.get_data(cache=True)),
                    frappe.conf.get("merchant_whatsapp_phone_number_id"),test,merchants)
    finally:
        db.close()
    return Response("EVENT_RECEIVED", content_type="text/plain")
