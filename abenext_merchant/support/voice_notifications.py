"""Notify only the authorized assigned agent after task creation."""
import frappe

def notify_task(task_name):
    task=frappe.get_doc("Merchant Follow Up Task",task_name)
    user=task.assigned_to
    if not user or not frappe.db.get_value("User",user,"enabled"):
        return
    if not frappe.has_permission("Merchant Follow Up Task",ptype="read",doc=task,user=user):
        return
    subject="New call follow-up task"
    with frappe.cache().lock("aripay-task-notification-"+task.name,timeout=60,blocking_timeout=5):
        if frappe.db.exists("Notification Log",{"for_user":user,"document_type":task.doctype,"document_name":task.name,"subject":subject}):
            return
        frappe.get_doc({"doctype":"Notification Log","for_user":user,"subject":subject,
            "type":"Alert","document_type":task.doctype,"document_name":task.name,
            "email_content":"A call follow-up task has been assigned to you."}).insert(ignore_permissions=True)
        frappe.db.commit()

def remind_due_tasks():
    from abenext_merchant.support.voice_settings import operational_settings
    from abenext_merchant.support.voice_access import settings
    try:
        _, cfg = settings()
    except (OSError, ValueError):
        return
    if not frappe.db.exists("DocType", "Merchant Follow Up Task"):
        return
    opts=operational_settings()
    if not opts.get("follow_up_reminders_enabled",False):
        return
    today=frappe.utils.today()
    rows=frappe.get_all("Merchant Follow Up Task",filters={"task_name":["like","Call follow-up CA%"],"status":["in",["Open","In Progress"]],"due_date":["<=",today]},fields=["name"],limit_page_length=0)
    for row in rows:
        try:
            task=frappe.get_doc("Merchant Follow Up Task",row.name)
            user=task.assigned_to
            if task.status not in ("Open","In Progress") or not task.due_date or not user or not frappe.db.get_value("User",user,"enabled"):
                continue
            if not frappe.has_permission(task.doctype,ptype="read",doc=task,user=user):
                continue
            subject=("Overdue" if str(task.due_date)<today else "Due today")+" call follow-up"
            with frappe.cache().lock("aripay-reminder-"+task.name,timeout=60,blocking_timeout=5):
                if frappe.db.exists("Notification Log",{"for_user":user,"document_type":task.doctype,"document_name":task.name,"subject":subject,"creation":[">=",today+" 00:00:00"]}):
                    continue
                frappe.get_doc({"doctype":"Notification Log","for_user":user,"subject":subject,"type":"Alert","document_type":task.doctype,"document_name":task.name}).insert(ignore_permissions=True)
                frappe.db.commit()
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title="Call follow-up reminder failed")
