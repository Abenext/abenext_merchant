import frappe

def install():
    if frappe.session.user!="Administrator":
        frappe.throw("Administrator required",frappe.PermissionError)
    from abenext_merchant.support import voice_settings,voice_history,voice_session,voice_queue_state,voice_unmatched
    modules=(voice_settings,voice_history,voice_session,voice_queue_state,voice_unmatched)
    for module in modules:
        module.install_schema()
    frappe.db.commit()
    return {"installed":[m.DOCTYPE for m in modules],"live_activation":False}
