import frappe

def install():
    if frappe.session.user!="Administrator":
        frappe.throw("Administrator required",frappe.PermissionError)
    from abenext_merchant.support import voice_settings,voice_history,voice_session,voice_queue_state,voice_unmatched
    modules=(voice_settings,voice_history,voice_session,voice_queue_state,voice_unmatched)
    for module in modules:
        module.install_schema()
    additions={
        voice_history.DOCTYPE:[x for x in voice_history.schema() if x["fieldname"] in ("review_status","reviewed_at")],
        voice_settings.DOCTYPE:[
            {"fieldname":"dialer_name","label":"Dialer Name","fieldtype":"Data","default":"Abipay Dialer","reqd":1},
            {"fieldname":"review_timeout_minutes","label":"Review Timeout Minutes","fieldtype":"Int","default":"30"},
            {"fieldname":"auto_unreviewed_task","label":"Auto Follow Up Task for Unreviewed Calls","fieldtype":"Check","default":"0"},
            {"fieldname":"follow_up_due_days","label":"Follow Up Due Days","fieldtype":"Int","default":"1"},
            {"fieldname":"follow_up_priority","label":"Follow Up Priority","fieldtype":"Select","options":"Low\nMedium\nHigh","default":"Medium"},
            {"fieldname":"follow_up_reminders_enabled","label":"Daily Follow Up Reminders","fieldtype":"Check","default":"0"},
            {"fieldname":"follow_up_default_agent","label":"Default Follow Up Agent","fieldtype":"Link","options":"User"},
            {"fieldname":"auto_voicemail_task","label":"Auto Voicemail Task","fieldtype":"Check","default":"1"},
            {"fieldname":"auto_missed_call_task","label":"Auto Missed Call Task","fieldtype":"Check","default":"1"}],
        voice_queue_state.DOCTYPE:[
            {"fieldname":"voicemail_consent","label":"Voicemail Consent","fieldtype":"Check"},
            {"fieldname":"voicemail_recording_sid","label":"Voicemail Recording SID","fieldtype":"Data"},
            {"fieldname":"voicemail_status","label":"Voicemail Status","fieldtype":"Select","options":"New\nListened\nResolved","default":"New"}]}
    for dt,fields in additions.items():
        doc=frappe.get_doc("DocType",dt)
        if not doc.custom:
            frappe.throw("Unexpected standard DocType: "+dt)
        changed=False
        for field in fields:
            if not any(x.fieldname==field["fieldname"] for x in doc.fields):
                doc.append("fields",field)
                changed=True
        if dt==voice_queue_state.DOCTYPE:
            status=next(x for x in doc.fields if x.fieldname=="status")
            if "Completed" not in status.options.splitlines():
                status.options+="\nCompleted"
                changed=True
        if changed:
            doc.save()
    frappe.db.commit()
    return {"installed":[m.DOCTYPE for m in modules],"live_activation":False}
