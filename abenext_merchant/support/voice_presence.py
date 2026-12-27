"""Advisory browser presence; not proof of provider connectivity."""
import frappe
from abenext_merchant.support.voice_access import agent_access, identity
from abenext_merchant.support.voice_session import DOCTYPE

TTL = 45

def key(user):
    return "aripay_voice_presence:" + identity(user)

@frappe.whitelist(methods=["POST"])
def heartbeat(available="true"):
    agent_access()
    user = frappe.session.user
    if available == "true":
        frappe.cache().set_value(key(user),1,expires_in_sec=TTL)
    elif available == "false":
        frappe.cache().delete_value(key(user))
    else:
        frappe.throw("Invalid presence")
    return {"expires_in":TTL}

def snapshot(candidates):
    online = [user for user in candidates if frappe.cache().get_value(key(user)) == 1]
    counts = {user:frappe.db.count(DOCTYPE,{"agent":user,"status":"active"}) for user in online}
    return online, counts
