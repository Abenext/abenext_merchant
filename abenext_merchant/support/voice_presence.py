"""Advisory browser presence; not proof of provider connectivity."""
import frappe
from abenext_merchant.support.voice_settings import operational_settings
from abenext_merchant.support.voice_access import agent_access, identity
from abenext_merchant.support.voice_session import DOCTYPE



def key(user):
    return "aripay_voice_presence:" + identity(user)

@frappe.whitelist(methods=["POST"])
def heartbeat(available="true"):
    agent_access()
    user = frappe.session.user
    ttl = operational_settings()["presence_expiry_seconds"]
    if available == "true":
        frappe.cache().set_value(key(user),1,expires_in_sec=ttl)
    elif available == "false":
        frappe.cache().delete_value(key(user))
    else:
        frappe.throw("Invalid presence")
    return {"expires_in":ttl,"heartbeat_seconds":operational_settings()["heartbeat_seconds"]}

def snapshot(candidates):
    online = [user for user in candidates if frappe.cache().get_value(key(user)) == 1]
    counts = {user:frappe.db.count(DOCTYPE,{"agent":user,"status":"active"}) for user in online}
    from abenext_merchant.support.voice_queue_state import DOCTYPE as QUEUE_DOCTYPE
    if frappe.db.exists("DocType", QUEUE_DOCTYPE):
        for user in online:
            counts[user] += frappe.db.count(QUEUE_DOCTYPE, {
                "assigned_agent": user, "status": "Inviting"
            })
    return online, counts
