import frappe
from abenext_merchant.support.voice_access import settings,identity
from abenext_merchant.support.voice_crm import normalize_number
from abenext_merchant.support.voice_conference import sid, call_from
from abenext_merchant.support.voice_history import DOCTYPE
from abenext_merchant.support.voice_numbers import verified_numbers

def capture(root_call_sid,leg_sid,direction,outcome):
    from twilio.rest import Client
    provider,cfg=settings()
    root=sid(root_call_sid,"CA")
    client=Client(provider["account_sid"],provider["auth_token"])
    call=client.calls(root).fetch()
    leg=client.calls(sid(leg_sid,"CA")).fetch() if leg_sid else None
    if call.account_sid!=provider["account_sid"] or (leg and (leg.account_sid!=provider["account_sid"] or leg.parent_call_sid!=root)):
        return
    if direction=="Incoming":
        number=normalize_number(call.to)
        customer=normalize_number(call_from(call))
        endpoint=leg.to if leg else ""
    elif direction=="Outgoing" and leg:
        number=normalize_number(call_from(leg))
        customer=normalize_number(leg.to)
        endpoint=call_from(call)
    else:
        return
    if number not in verified_numbers(provider,cfg):
        return
    users=[u for u,a in cfg.get("agents",{}).items() if a.get("enabled") is True and number in a.get("numbers",[]) and endpoint=="client:"+identity(u)]
    if len(users)!=1:
        return
    user=users[0]
    original=frappe.session.user
    try:
        frappe.set_user(user)
        from abenext_merchant.support.voice_voicemail_management import merchant_matches
        matches=merchant_matches(customer)
    finally:
        frappe.set_user(original)
    with frappe.cache().lock("aripay-history-"+root,timeout=60,blocking_timeout=5):
        if frappe.db.exists(DOCTYPE,root):
            return
        started=leg.start_time if leg else call.start_time
        from frappe.utils import get_system_timezone
        from zoneinfo import ZoneInfo
        if started and started.tzinfo:
            started=started.astimezone(ZoneInfo(get_system_timezone())).replace(tzinfo=None)
        frappe.get_doc({"doctype":DOCTYPE,"call_sid":root,"agent":user,"direction":direction,
            "master_data":matches[0].name if len(matches)==1 else None,"customer_number":customer,
            "business_number":number,"call_status":outcome,"started_at":started or frappe.utils.now_datetime(),
            "duration_seconds":int((leg.duration if leg else call.duration) or 0),"review_status":"Pending"}).insert(ignore_permissions=True)
        frappe.db.commit()

def capture_queue(name):
    from twilio.rest import Client
    from abenext_merchant.support.voice_queue_state import DOCTYPE as QUEUE
    provider,cfg=settings()
    row=frappe.get_doc(QUEUE,name)
    if row.status!="Connected" or not row.assigned_agent or not row.invited_call_sid:
        return
    root=sid(row.root_call_sid,"CA")
    client=Client(provider["account_sid"],provider["auth_token"])
    call=client.calls(root).fetch()
    leg=client.calls(sid(row.invited_call_sid,"CA")).fetch()
    cf=client.conferences(sid(row.conference_sid,"CF")).fetch()
    if any(x.account_sid!=provider["account_sid"] for x in (call,leg,cf)) or cf.friendly_name!="aripay-"+root:
        return
    if call.status!="completed" or leg.status!="completed" or cf.status!="completed":
        return
    if leg.to!="client:"+identity(row.assigned_agent) or normalize_number(call.to)!=row.business_number or row.business_number not in verified_numbers(provider,cfg):
        return
    if int(leg.duration or 0)<=0:
        return
    user=row.assigned_agent
    assignment=cfg.get("agents",{}).get(user,{})
    if assignment.get("enabled") is not True or row.business_number not in assignment.get("numbers",[]) or not frappe.db.get_value("User",user,"enabled"):
        return
    customer=normalize_number(call_from(call))
    original=frappe.session.user
    try:
        frappe.set_user(user)
        from abenext_merchant.support.voice_voicemail_management import merchant_matches
        matches=merchant_matches(customer)
    finally:
        frappe.set_user(original)
    with frappe.cache().lock("aripay-history-"+root,timeout=60,blocking_timeout=5):
        if not frappe.db.exists(DOCTYPE,root):
            started=leg.start_time
            from frappe.utils import get_system_timezone
            from zoneinfo import ZoneInfo
            if started and started.tzinfo:
                started=started.astimezone(ZoneInfo(get_system_timezone())).replace(tzinfo=None)
            frappe.get_doc({"doctype":DOCTYPE,"call_sid":root,"agent":user,"direction":"Incoming",
                "master_data":matches[0].name if len(matches)==1 else None,"customer_number":customer,
                "business_number":row.business_number,"call_status":"completed","started_at":started or frappe.utils.now_datetime(),
                "duration_seconds":int(leg.duration),"review_status":"Pending"}).insert(ignore_permissions=True)
        from abenext_merchant.support.voice_session import DOCTYPE as SESSION
        consented_sid=frappe.db.get_value(SESSION,root,"consented_recording_sid")
        recordings=client.conferences(cf.sid).recordings.list(limit=2) if consented_sid else []
        if len(recordings)==1:
            rec=recordings[0]
            if rec.sid==consented_sid and rec.account_sid==provider["account_sid"] and rec.status=="completed" and rec.conference_sid==cf.sid:
                frappe.db.set_value(DOCTYPE,root,{"recording_sid":sid(rec.sid,"RE"),"recording_status":"completed","recording_consent":1})
            elif rec.status in ("in-progress","processing","stopped","paused"):
                frappe.db.commit()
                return
        frappe.db.set_value(QUEUE,name,"status","Completed")
        from abenext_merchant.support.voice_session import DOCTYPE as SESSION
        if frappe.db.exists(SESSION,root):
            frappe.db.set_value(SESSION,root,"status","completed")
        frappe.db.commit()

def reconcile_active_sessions(provider=None):
    """Release only verified ended conferences, independently of queue/history flags."""
    if provider is None:
        provider,_=settings()
    completed=0
    # Keep workload reconciliation independent of recording/history completion.
    # Only a verified terminal conference may clear a durable active session.
    from abenext_merchant.support.voice_session import DOCTYPE as SESSION
    from abenext_merchant.support.voice_provider_busy import make_client
    from abenext_merchant.support.voice_recovery import conference_ended
    if frappe.db.exists("DocType",SESSION):
        client=make_client(provider)
        for session in frappe.get_all(SESSION,filters={"status":"active"},
            fields=["name","root_call_sid","conference_sid"],order_by="modified asc",limit_page_length=100):
            try:
                if conference_ended(client,provider["account_sid"],session.root_call_sid,session.conference_sid):
                    # Recheck the exact row under a DB lock to avoid replacing
                    # a changed session. Leave history and queue rows intact.
                    rows=frappe.db.sql("select status,root_call_sid,conference_sid from `tabAbenext Voice Session` where name=%s for update",(session.name,),as_dict=True)
                    if rows and rows[0].status=="active" and rows[0].root_call_sid==session.root_call_sid and rows[0].conference_sid==session.conference_sid:
                        frappe.db.set_value(SESSION,session.name,"status","completed")
                        completed+=1
                    frappe.db.commit()
            except Exception:
                frappe.db.rollback()
                frappe.log_error(title="Voice session reconciliation failed")
    return {"completed":completed}


def reconcile_completed_queue():
    try:
        provider,cfg=settings()
    except (OSError,ValueError):
        return
    from abenext_merchant.support.voice_outgoing import reconcile
    from abenext_merchant.support.voice_transfer_recovery import reconcile as reconcile_transfers
    reconcile_active_sessions(provider)
    reconcile_transfers()
    reconcile()
    if cfg.get("queue_dispatch_enabled") is not True:
        return
    from abenext_merchant.support.voice_queue_state import DOCTYPE as QUEUE
    if not frappe.db.exists("DocType",QUEUE) or not frappe.db.exists("DocType",DOCTYPE):
        return
    for row in frappe.get_all(QUEUE,filters={"status":"Connected"},fields=["name"],limit_page_length=100,order_by="queued_at asc"):
        try:
            capture_queue(row.name)
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title="Queue history reconciliation failed")
