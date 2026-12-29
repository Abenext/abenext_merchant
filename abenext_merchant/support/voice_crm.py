"""CRM integration for the smart call center. No provider calls."""
import re
import frappe

def normalize_number(value):
    value = str(value or "").strip()
    if not re.fullmatch(r"[+0-9().\s-]+", value):
        return ""
    digits = re.sub(r"\D", "", value)
    if len(digits) == 10 and not value.startswith("+"):
        digits = "1" + digits
    if not 8 <= len(digits) <= 15 or digits.startswith("0"):
        return ""
    return "+" + digits

def require_user():
    if frappe.session.user == "Guest":
        frappe.throw("Login required", frappe.PermissionError)

@frappe.whitelist()
def merchant_numbers(master_data):
    require_user()
    doc = frappe.get_doc("Master Data", master_data)
    doc.check_permission("read")
    return {"master_data": doc.name, "merchant": doc.business_dba,
            "mid": doc.mid_number, "cell": normalize_number(doc.cell_number),
            "business": normalize_number(doc.business_phone_number)}

@frappe.whitelist()
def create_follow_up(master_data, subject, description="", due_date=None):
    require_user()
    merchant = frappe.get_doc("Master Data", master_data)
    merchant.check_permission("read")
    subject = str(subject or "").strip()
    if not subject or len(subject) > 140:
        frappe.throw("Enter a valid task subject")
    task = frappe.get_doc({"doctype": "Merchant Follow Up Task",
        "task_name": subject, "master_data": merchant.name,
        "mid_number": merchant.mid_number, "assigned_to": frappe.session.user,
        "description": str(description or "")[:10000], "status": "Open",
        "priority": "Medium", "due_date": due_date or None})
    task.insert()
    return {"name": task.name}

@frappe.whitelist()
def identify_caller(number):
    from abenext_merchant.support.voice_access import agent_access
    from abenext_merchant.support.voice_voicemail_management import merchant_matches
    agent_access()
    number=normalize_number(number)
    matches=merchant_matches(number)
    return {"number":number,"agent":frappe.session.user,"agent_name":frappe.db.get_value("User",frappe.session.user,"full_name"),
            "matches":[merchant_numbers(row.name) for row in matches]}
