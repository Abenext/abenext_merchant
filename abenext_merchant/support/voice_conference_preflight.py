"""Administrator-only readiness report; no calls, credential output or settings changes."""
import inspect
import frappe

def check():
    if frappe.session.user != "Administrator":
        frappe.throw("Administrator required",frappe.PermissionError)
    from .voice_session import DOCTYPE as SESSION
    from .voice_queue_state import DOCTYPE as QUEUE
    from .voice_outgoing import DOCTYPE as OUTGOING
    from .voice_history import DOCTYPE as HISTORY
    required={SESSION:("root_call_sid","conference_sid","agent_call_sid","customer_call_sid","business_number","agent","status","transfer_journal","consented_recording_sid"),
        QUEUE:("root_call_sid","conference_sid","invited_call_sid","assigned_agent","status","expires_at","business_number"),
        OUTGOING:("root_call_sid","conference_sid","customer_call_sid","agent","status","destination","business_number"),
        HISTORY:("call_sid","agent","recording_sid","recording_status","recording_consent")}
    missing={}
    for name,fields in required.items():
        if not frappe.db.exists("DocType",name):
            missing[name]=["DocType missing"]
        else:
            meta=frappe.get_meta(name)
            absent=[field for field in fields if not meta.has_field(field) or not frappe.db.has_column(name,field)]
            if absent:
                missing[name]=absent
    sdk={}
    try:
        from twilio.rest.api.v2010.account.conference.participant import ParticipantList
        from importlib.metadata import version
        params=inspect.signature(ParticipantList.create).parameters
        sdk={"version":version("twilio"),"missing_parameters":[p for p in ("from_","to","beep","timeout","time_limit","end_conference_on_exit","start_conference_on_enter") if p not in params]}
    except (ImportError,ValueError,TypeError):
        sdk={"error":"Twilio SDK unavailable or incompatible"}
    flags={}
    try:
        from .voice_access import settings
        _,cfg=settings()
        flags={key:cfg.get(key) is True for key in ("conference_incoming_enabled","conference_outgoing_enabled","queue_dispatch_enabled","live_calls")}
        pilot=cfg.get("conference_pilot_numbers")
        flags["pilot_count"]=len(pilot) if isinstance(pilot,list) else 0
    except (OSError,ValueError,TypeError,AttributeError):
        flags={"error":"Private voice configuration unavailable"}
    flags["external_participant_enabled"]=frappe.conf.get("merchant_external_conference_enabled") in (1,"1",True)
    return {"schema_missing":missing,"sdk":sdk,"configuration":flags,
        "local_checks_passed":not missing and not sdk.get("error") and not sdk.get("missing_parameters") and not flags.get("error"),
        "live_call_verified":False}
