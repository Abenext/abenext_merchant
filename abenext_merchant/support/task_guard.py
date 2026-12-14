"""Fail-closed authorization for the existing merchant task Before Save script."""
from .task_bridge import record_names, read_event, _matches, _assignee
from .inbox import open_store


def allowed(frappe, issue, communication, merchant, request_type, assigned_to):
    if frappe.session.user != "Administrator":
        return False
    if frappe.conf.get("merchant_whatsapp_task_bridge_enabled") != 1:
        return False
    if not frappe.flags.get("in_safe_exec"):
        return False
    flag = frappe.flags.get("merchant_whatsapp_verified_event")
    if not isinstance(flag, dict):
        return False
    if request_type not in ("Issue", "Talk to Support"):
        return False
    if any(flag.get(k) != v for k,v in (
        ("issue",issue),("communication",communication),("merchant",merchant),
        ("request_type",request_type))):
        return False
    key = flag.get("event_key")
    phone_id = frappe.conf.get("merchant_whatsapp_phone_number_id")
    if not phone_id or not assigned_to or assigned_to != _assignee(frappe):
        return False
    try:
        if record_names(key) != (issue,communication):
            return False
        db = open_store(frappe.get_site_path("private"))
        try:
            event = read_event(db,key,phone_id)
        finally:
            db.close()
        matches = _matches(frappe,event["sender"])
        if len(matches)!=1 or matches[0].name!=merchant or not matches[0].mid:
            return False
        if event.get("merchant")!=merchant or str(event.get("phone_id"))!=str(phone_id):
            return False
        if not frappe.db.exists("Issue",issue):
            return False
        incoming = frappe.db.get_value("Communication",communication,
            ["communication_medium","sent_or_received","reference_doctype","reference_name",
             "phone_no","message_id"],as_dict=True)
        if not incoming or any(incoming.get(k)!=v for k,v in (
            ("communication_medium","Chat"),("sent_or_received","Received"),
            ("reference_doctype","Issue"),("reference_name",issue),
            ("phone_no",event["sender"]),("message_id",event["source_id"]))):
            return False
        if frappe.db.exists("Merchant Follow Up Task",{"source_issue":issue}):
            return False
        return True
    except (ValueError,TypeError,KeyError,OSError):
        return False
