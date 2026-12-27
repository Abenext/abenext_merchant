"""Conference state storage. Only trusted server callbacks may populate sessions."""
import frappe
from abenext_merchant.support.voice_access import agent_access
from abenext_merchant.support.voice_conference import set_participant_hold, sid
from abenext_merchant.support.voice_conference_access import authorize

DOCTYPE = "AriPay Voice Session"

def install_schema():
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required", frappe.PermissionError)
    if frappe.db.exists("DocType", DOCTYPE):
        return
    fields = [{"fieldname": key, "label": key.replace("_"," ").title(), "fieldtype":"Data", "reqd":1}
              for key in ("root_call_sid","conference_sid","agent_call_sid","customer_call_sid","business_number","status")]
    fields[0]["unique"] = 1
    fields.append({"fieldname":"agent","label":"Agent","fieldtype":"Link","options":"User","reqd":1})
    frappe.get_doc({"doctype":"DocType","name":DOCTYPE,"module":"Abenext Merchant","custom":1,
        "autoname":"field:root_call_sid","fields":fields,"permissions":[{"role":"System Manager","read":1}]}).insert()

@frappe.whitelist(methods=["POST"])
def hold_customer(root_call_sid, hold):
    from twilio.rest import Client
    provider, cfg, _, _ = agent_access()
    root_call_sid = sid(root_call_sid,"CA")
    if hold not in (True, False, "true", "false"):
        frappe.throw("Invalid hold state")
    hold = hold is True or hold == "true"
    state = frappe.db.get_value(DOCTYPE, {"root_call_sid":root_call_sid,"agent":frappe.session.user},
        ["root_call_sid","conference_sid","agent_call_sid","customer_call_sid","business_number","status","agent"], as_dict=True)
    if not state:
        frappe.throw("Conference unavailable", frappe.PermissionError)
    client = Client(provider["account_sid"],provider["auth_token"])
    conference, customer = authorize(client,state)
    from abenext_merchant.support.voice_conference import audio_url
    participant = client.conferences(conference).participants(customer)
    kwargs = {"hold":hold}
    if hold:
        base = cfg.get("public_base_url","").rstrip("/")
        kwargs.update(hold_url=audio_url(base+"/api/method/abenext_merchant.support.voice_music.hold"),hold_method="POST")
    result = participant.update(**kwargs)
    return {"hold":bool(result.hold)}
