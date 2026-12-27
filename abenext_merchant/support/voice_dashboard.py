import frappe
from abenext_merchant.support.voice_access import agent_access
from abenext_merchant.support.voice_history import DOCTYPE as HISTORY
from abenext_merchant.support.voice_queue_state import DOCTYPE as QUEUE

@frappe.whitelist()
def summary():
    provider,cfg,agent,numbers=agent_access()
    user=frappe.session.user
    history={"agent":user,"business_number":["in",numbers]}
    queue={"business_number":["in",numbers]}
    def count(dt,filters):
        return frappe.db.count(dt,filters) if frappe.db.exists("DocType",dt) else 0
    tasks=frappe.get_list("Merchant Follow Up Task",filters={"assigned_to":user,"status":["in",["Open","In Progress"]],"task_name":["like","Call follow-up CA%"]},fields=["count(name) as total"])
    return {"incoming":count(HISTORY,{**history,"direction":"Incoming"}),
        "outgoing":count(HISTORY,{**history,"direction":"Outgoing"}),
        "pending_review":count(HISTORY,{**history,"call_status":"completed","review_status":"Pending"}),
        "waiting":count(QUEUE,{**queue,"status":"Waiting"}),
        "new_voicemail":count(QUEUE,{**queue,"voicemail_consent":1,"voicemail_recording_sid":["!=",""],"voicemail_status":"New"}),
        "pending_tasks":tasks[0].total if tasks else 0}
