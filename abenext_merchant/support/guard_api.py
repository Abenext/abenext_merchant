"""Read-only permission decision; callers cannot create or modify a trusted flag."""
import frappe
from .task_guard import allowed


@frappe.whitelist(methods=["GET","POST"])
def whatsapp_intake_allowed(issue, communication, merchant, request_type, assigned_to):
    return allowed(frappe,issue,communication,merchant,request_type,assigned_to)
