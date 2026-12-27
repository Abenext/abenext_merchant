"""Explicit, offline branding migration for custom voice DocTypes.

Run only on a backed-up site with voice traffic and workers stopped.
Do not merge duplicate schemas or delete call history.
"""
import frappe

RENAMES = {
    "Smart Call Center Settings": "Abenext Call Center Settings",
    "AriPay Voice Call": "Abenext Voice Call",
    "AriPay Voice Session": "Abenext Voice Session",
    "AriPay Voice Queue": "Abenext Voice Queue",
    "AriPay Pending Merchant Identification": "Abenext Pending Merchant Identification",
    "AriPay Outgoing Conference": "Abenext Outgoing Conference"
}

def migrate():
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required", frappe.PermissionError)
    # Preflight every pair before any DDL (MariaDB DDL can commit).
    for old, new in RENAMES.items():
        exists = [name for name in (old, new) if frappe.db.exists("DocType", name)]
        if len(exists) > 1:
            frappe.throw("Both legacy and new DocTypes exist; resolve manually: " + old)
        for name in exists:
            meta = frappe.get_doc("DocType", name)
            if not meta.custom or meta.module != "Abenext Merchant":
                frappe.throw("Unexpected DocType ownership: " + name)
    for old, new in RENAMES.items():
        if frappe.db.exists("DocType", old):
            frappe.rename_doc("DocType", old, new, force=True)
            frappe.clear_cache(doctype=new)
    settings = RENAMES["Smart Call Center Settings"]
    if frappe.db.exists("DocType", settings):
        doc = frappe.get_doc("DocType", settings)
        for field in doc.fields:
            if field.fieldname == "dialer_name" and field.default in ("Abipay Dialer", "AriPay Dialer", "Aripay Dialer"):
                field.default = "Abenext Dialer"
                doc.save()
                break
        if frappe.db.get_single_value(settings, "dialer_name") in ("Abipay Dialer", "AriPay Dialer", "Aripay Dialer"):
            frappe.db.set_single_value(settings, "dialer_name", "Abenext Dialer")
        frappe.clear_cache(doctype=settings)
