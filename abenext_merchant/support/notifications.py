"""Pure task notification and rating plans. No automatic external sends."""
from .routing import plan_update, plan_rating


def task_notice(task, old_status, *, verified=False, consented=False, enabled=False):
    if task.get("support_channel")!="WhatsApp" or not task.get("source_issue") or not task.get("source_communication"):
        return None
    plan=plan_update("WhatsApp",task.get("name"),old_status,task.get("status"),
                     enabled=enabled,consented=consented,contact_verified=verified,source_verified=verified)
    if not plan:
        return None
    task_id=task["name"]
    labels={"request_received":"Your support request has been received.",
            "work_started":"Our support team is working on your request.",
            "completed_rating":"Your support task is complete. Please reply to this message with a rating from 1 to 5."}
    return dict(plan,body="Task "+task_id+": "+labels[plan["event"]],
                requires_service_window_or_approved_template=True)


def rating_value(task,event,*,verified=False,enabled=False):
    if task.get("support_channel")!="WhatsApp":
        return None
    return plan_rating(event.get("body"),completed=task.get("status")=="Completed",
        sender_verified=verified and event.get("merchant")==task.get("master_data"),
        thread_verified=bool(task.get("rating_message") and event.get("reply_to")==task.get("rating_message")),
        already_rated=bool(task.get("feedback_rating")),enabled=enabled)
