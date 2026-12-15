"""Staff-only config and current Master Data dial targets. Never initiates calls."""
import frappe
from .ringcentral import configuration,targets


def _staff():
    return frappe.session.user!="Guest" and (
        frappe.session.user=="Administrator" or
        bool(set(frappe.get_roles()) & {"Ariipay","System Manager"}))


@frappe.whitelist(methods=["GET"])
def config():
    if not _staff():
        frappe.throw("Not permitted",frappe.PermissionError)
    return configuration(frappe.conf)


@frappe.whitelist(methods=["POST"])
def merchant_numbers(merchant):
    if not _staff():
        frappe.throw("Not permitted",frappe.PermissionError)
    cfg=configuration(frappe.conf)
    if not cfg["enabled"] or not cfg["configured"]:
        frappe.throw("RingCentral is not configured")
    doc=frappe.get_doc("Master Data",merchant)
    doc.check_permission("read")
    return {"merchant":doc.name,"numbers":targets(doc)}
