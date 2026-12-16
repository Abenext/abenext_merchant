"""Read-only permission decision; callers cannot create or modify a trusted flag."""
import frappe
from .task_guard import allowed


@frappe.whitelist(methods=["GET","POST"])
def whatsapp_intake_allowed(issue, communication, merchant, request_type, assigned_to):
    if isinstance(issue,str) and issue.startswith("TW-I-"):
        from .twilio_tasks import allowed as twilio_allowed
        return twilio_allowed(frappe,issue,communication,merchant,request_type,assigned_to)
    return allowed(frappe,issue,communication,merchant,request_type,assigned_to)


@frappe.whitelist(methods=["GET","POST"])
def whatsapp_rating_allowed(task, communication, rating):
    from .lifecycle import rating_allowed
    return rating_allowed(frappe, task, communication, rating)
