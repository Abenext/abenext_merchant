import frappe

def install():
    if frappe.session.user!="Administrator":
        frappe.throw("Administrator required",frappe.PermissionError)
    from abenext_merchant.support import voice_settings,voice_history,voice_session,voice_queue_state,voice_unmatched,voice_outgoing
    from abenext_merchant.support.voice_branding import migrate
    migrate()
    modules=(voice_settings,voice_history,voice_session,voice_queue_state,voice_unmatched,voice_outgoing)
    for module in modules:
        module.install_schema()
    additions={
        voice_history.DOCTYPE:voice_history.schema(),
        voice_settings.DOCTYPE:voice_settings.schema(),
        voice_session.DOCTYPE:[{"fieldname":"consented_recording_sid","label":"Consented Recording SID","fieldtype":"Data"},
            {"fieldname":"transfer_journal","label":"Transfer Recovery Journal","fieldtype":"Long Text","hidden":1,"read_only":1}],
        voice_queue_state.DOCTYPE:[
            {"fieldname":"invited_call_sid","label":"Invited Call SID","fieldtype":"Data","unique":1},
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
        if dt==voice_settings.DOCTYPE:
            order={f["fieldname"]:i for i,f in enumerate(fields)}
            doc.fields.sort(key=lambda f:order.get(f.fieldname,len(order)+f.idx))
            for i,field in enumerate(doc.fields,1):field.idx=i
            changed=True
        if changed:
            doc.save()
    from abenext_merchant.support import twilio_form
    twilio_form.install_schema()
    from abenext_merchant.support.voice_workspace import install_workspace
    workspace = install_workspace()
    frappe.db.commit()
    return {"installed":[m.DOCTYPE for m in modules]+[twilio_form.DOCTYPE],"workspace":workspace,"live_activation":False}
