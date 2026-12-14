"""Permission-aware CRM calling readiness endpoint."""
import frappe
from .calling import permission_status


@frappe.whitelist(methods=["GET","POST"])
def status(merchant,recipient):
    return permission_status(merchant,recipient)
