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
