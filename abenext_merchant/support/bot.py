"""Customer-facing conversation planning; execution requires verified provenance."""
from .routing import plan_intake


def next_action(event, state, merchants, *, authenticated=False, enabled=False, assignee=None):
    if not enabled:
        return {"action": "disabled"}
    if not authenticated:
        return {"action": "manual_review", "reason": "unverified_source"}
    selection = event.get("selection")
    if selection == "merchant_issue":
        return {"action": "ask_issue", "next_state": "awaiting_issue"}
    if selection == "merchant_support":
        return plan_intake("WhatsApp", event.get("sender"), event.get("source_id"),
                           merchants, authenticated=True, enabled=True, assignee=assignee,
                           request_type="Talk to Support")
    if state == "awaiting_issue" and event.get("kind") == "text":
        return plan_intake("WhatsApp", event.get("sender"), event.get("source_id"),
                           merchants, authenticated=True, enabled=True, assignee=assignee,
                           request_type="Issue", body=event.get("body"))
    if event.get("kind") == "text" and str(event.get("body") or "").strip().lower() in {
        "hi", "hello", "hey", "menu", "start"
    }:
        return {"action": "show_menu", "next_state": "menu"}
    return {"action": "manual_review", "reason": "unrecognized_request"}
