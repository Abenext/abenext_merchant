"""Restricted, read-only customer portal. Never accept a phone as authorization."""
import frappe
from abenext_merchant.support.voice_crm import normalize_number

ACCESS = "Abenext Merchant Portal Access"
CHILD = "Abenext Portal Merchant"
MASTER = "Master Data"
TASK = "Merchant Follow Up Task"
SAFE_ROLES = {"All", "Guest", "Website User"}
MAX_MERCHANTS = 100

def deny():
    frappe.throw("Merchant portal access is not available. Contact AriPay support.", frappe.PermissionError)

def account_number(user):
    if not user or user in ("Guest", "Administrator"):
        deny()
    row = frappe.db.get_value("User", user, ["enabled", "user_type", "mobile_no"], as_dict=True)
    if not row or not row.enabled or row.user_type != "Website User":
        deny()
    if set(frappe.get_roles(user)) - SAFE_ROLES:
        deny()
    if frappe.get_meta("User").has_field("assistant_enabled") and frappe.db.get_value("User", user, "assistant_enabled"):
        deny()
    number = normalize_number(row.mobile_no)
    if not number or row.mobile_no != number:
        deny()
    # Frappe mobile login uses the stored number. Reject ambiguous accounts.
    if frappe.db.count("User", {"mobile_no": number}) != 1:
        deny()
    return number

def approved_records(user, number):
    access = frappe.db.get_value(ACCESS, {"portal_user": user, "enabled": 1}, ["name", "cell_number"], as_dict=True)
    if not access or access.cell_number != number:
        deny()
    ids = frappe.get_all(CHILD, filters={"parent": access.name, "parenttype": ACCESS, "parentfield": "merchants"},
                         pluck="master_data", limit_page_length=MAX_MERCHANTS + 1)
    if not ids or len(ids) > MAX_MERCHANTS or len(set(ids)) != len(ids):
        deny()
    rows = frappe.get_all(MASTER, filters={"name": ["in", ids]},
                          fields=["name", "cell_number", "mid_number", "business_dba", "company", "status"],
                          limit_page_length=MAX_MERCHANTS)
    # A changed or missing phone immediately removes that merchant's access.
    return [r for r in rows if normalize_number(r.cell_number) == number]

@frappe.whitelist(methods=["POST"])
def dashboard():
    user = frappe.session.user
    rows = approved_records(user, account_number(user))
    ids = [r.name for r in rows]
    merchants = {r.name: {"name": r.name, "mid": r.mid_number or "", "business": r.business_dba or r.name,
                           "merchant": r.company or "", "status": r.status or "",
                           "total": 0, "completed": 0, "open": 0, "in_progress": 0, "cancelled": 0}
                 for r in rows}
    # Only customer-visible requests are counted. No internal notes, descriptions,
    # staff identity, personal details, bank data or attachments are returned.
    requests = []
    if ids:
        groups = frappe.get_all(TASK, filters={"master_data": ["in", ids], "archived": 0, "customer_updates_enabled": 1},
                               fields=["master_data", "status", "count(name) as count"],
                               group_by="master_data, status", limit_page_length=0)
        for g in groups:
            item = merchants.get(g.master_data)
            if not item:
                continue
            count = int(g.count or 0)
            item["total"] += count
            key = {"Completed": "completed", "Open": "open", "In Progress": "in_progress", "Cancelled": "cancelled"}.get(g.status)
            if key:
                item[key] += count
        recent = frappe.get_all(TASK, filters={"master_data": ["in", ids], "archived": 0, "customer_updates_enabled": 1},
                               fields=["name", "master_data", "status", "creation", "progress"],
                               order_by="creation desc, name desc", limit_page_length=100)
        for t in recent:
            if t.master_data in merchants:
                requests.append({"id": t.name, "business": merchants[t.master_data]["business"],
                                 "status": t.status, "created": str(t.creation)[:10],
                                 "progress": max(0, min(100, float(t.progress or 0)))})
    results = sorted(merchants.values(), key=lambda m: (m["business"].lower(), m["name"]))
    totals = {k: sum(m[k] for m in results) for k in ("total", "completed", "open", "in_progress", "cancelled")}
    frappe.local.response.setdefault("headers", {})["Cache-Control"] = "no-store, private"
    return {"merchants": results, "totals": totals, "requests": requests}
