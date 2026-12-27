"""Queue worker planning. No telephony mutations until dispatch is wired."""
import frappe
from abenext_merchant.support.voice_queue_state import DOCTYPE
from abenext_merchant.support.voice_queue import next_agents, timeout_policy
from abenext_merchant.support.voice_access import settings

def plan_pending(limit=100):
    provider,cfg = settings()
    now = frappe.utils.now_datetime()
    rows = frappe.get_all(DOCTYPE,filters={"status":"Waiting"},
        fields=["name","root_call_sid","business_number","expires_at","conference_sid"],
        order_by="queued_at asc, name asc",limit_page_length=max(1,min(int(limit),100)))
    decisions = []
    reserved = set()
    for row in rows:
        expiry = timeout_policy(frappe.utils.get_datetime(row.expires_at),now)
        if expiry:
            decisions.append({"queue":row.name,"action":"Expire","policy":expiry})
            continue
        if not row.conference_sid:
            continue
        agents = [a for a in next_agents(provider,cfg,row.business_number) if a not in reserved]
        if agents:
            reserved.update(agents)
            decisions.append({"queue":row.name,"action":"Invite","agents":agents})
    return decisions

def dispatch_invitation(queue_name):
    """Internal job only. Ambiguous REST failures retain claim for reconciliation."""
    from twilio.rest import Client
    from abenext_merchant.support.voice_conference_dial import invite_incoming_agent
    provider,cfg = settings()
    if cfg.get("queue_dispatch_enabled") is not True:
        return {"status":"Disabled"}
    with frappe.cache().lock("aripay-voice-queue-dispatch",timeout=120,blocking_timeout=1):
        rows = frappe.db.sql("select name, root_call_sid, business_number, expires_at, conference_sid, status from `tabAbenext Voice Queue` where name=%s for update",(queue_name,),as_dict=True)
        if not rows or rows[0].status!="Waiting":
            return {"status":"Skipped"}
        row = rows[0]
        if not row.conference_sid or timeout_policy(frappe.utils.get_datetime(row.expires_at),frappe.utils.now_datetime()):
            return {"status":"Skipped"}
        agents = next_agents(provider,cfg,row.business_number)
        agents = [a for a in agents if not frappe.db.exists(DOCTYPE,{"assigned_agent":a,"status":"Inviting"})]
        if not agents:
            return {"status":"Waiting"}
        from abenext_merchant.support.voice_presence import lock, snapshot
        user = None
        for candidate in agents:
            # Same per-agent lock as browser reservations. Persist the invitation
            # before releasing it; no provider mutation happens inside this lock.
            with lock(candidate):
                # End the earlier read transaction before checking current claims.
                # The outer queue-dispatch lock still protects the queue row.
                frappe.db.rollback()
                current = frappe.db.get_value(DOCTYPE, row.name, ["status", "expires_at"], as_dict=True)
                if not current or current.status != "Waiting" or timeout_policy(frappe.utils.get_datetime(current.expires_at), frappe.utils.now_datetime()):
                    return {"status": "Skipped"}
                online, counts = snapshot([candidate], provider)
                if candidate not in online or counts.get(candidate, 1):
                    continue
                frappe.db.set_value(DOCTYPE,row.name,{"status":"Inviting","assigned_agent":candidate})
                frappe.db.commit()
                user = candidate
                break
        if user is None:
            return {"status":"Waiting"}
        client = Client(provider["account_sid"],provider["auth_token"])
        participant = invite_incoming_agent(client,provider,cfg,row.root_call_sid,row.conference_sid,row.business_number,user)
        frappe.db.set_value(DOCTYPE,row.name,"invited_call_sid",participant.call_sid)
        frappe.db.commit()
        return {"status":"Inviting","participant_sid":participant.call_sid}

def expire_waiting(queue_name):
    from twilio.rest import Client
    from twilio.twiml.voice_response import VoiceResponse
    from abenext_merchant.support.voice_conference import sid
    from abenext_merchant.support.voice_crm import normalize_number
    provider,cfg = settings()
    if cfg.get("queue_dispatch_enabled") is not True:
        return
    with frappe.cache().lock("aripay-voice-queue-dispatch",timeout=120,blocking_timeout=1):
        row = frappe.db.get_value(DOCTYPE,queue_name,["root_call_sid","business_number","status","expires_at"],as_dict=True)
        if not row or row.status!="Waiting":
            return
        policy = timeout_policy(frappe.utils.get_datetime(row.expires_at),frappe.utils.now_datetime())
        if not policy:
            return
        client = Client(provider["account_sid"],provider["auth_token"])
        root = sid(row.root_call_sid,"CA")
        call = client.calls(root).fetch()
        if call.account_sid!=provider["account_sid"] or normalize_number(call.to)!=row.business_number:
            raise ValueError("Queue call identity mismatch")
        if call.status in ("queued","ringing","in-progress"):
            response = VoiceResponse()
            if policy["action"] in ("Announcement","Voicemail"):
                response.say(policy["announcement"])
            from abenext_merchant.support.voice_settings import operational_settings
            if policy["action"]=="Voicemail" and operational_settings()["voicemail_enabled"]:
                from abenext_merchant.support.voice_voicemail import consent_prompt
                response = consent_prompt(cfg)
                frappe.db.set_value(DOCTYPE,queue_name,"status","Expired")
                frappe.db.commit()
            else:
                response.hangup()
            client.calls(root).update(twiml=str(response))
        frappe.db.set_value(DOCTYPE,queue_name,"status","Expired")
        frappe.enqueue("abenext_merchant.support.voice_auto_task.process_event",root_call_sid=root,reason="Missed Call",enqueue_after_commit=True)
        frappe.db.commit()

def run_pending():
    try:
        _,cfg = settings()
    except (OSError,ValueError):
        return
    if cfg.get("queue_dispatch_enabled") is not True or not frappe.db.exists("DocType",DOCTYPE):
        return
    reconcile_pending()
    for decision in plan_pending():
        try:
            if decision["action"]=="Expire":
                expire_waiting(decision["queue"])
            elif decision["action"]=="Invite":
                dispatch_invitation(decision["queue"])
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title="Voice queue dispatch requires reconciliation")

def reconcile_pending():
    from twilio.rest import Client
    from abenext_merchant.support.voice_access import identity
    provider,cfg = settings()
    client = Client(provider["account_sid"],provider["auth_token"])
    rows = frappe.get_all(DOCTYPE,filters={"status":["in",["Waiting","Inviting"]]},
        fields=["name","root_call_sid","conference_sid","status","invited_call_sid","assigned_agent"],order_by="queued_at asc, name asc",limit_page_length=100)
    for row in rows:
        try:
            with frappe.cache().lock("aripay-voice-queue-dispatch",timeout=120,blocking_timeout=1):
                if frappe.db.get_value(DOCTYPE,row.name,"status")!=row.status:
                    continue
                root = client.calls(row.root_call_sid).fetch()
                if root.account_sid!=provider["account_sid"]:
                    continue
                if root.status in ("completed","failed","busy","no-answer","canceled"):
                    frappe.db.set_value(DOCTYPE,row.name,"status","Cancelled")
                    if row.status=="Waiting" and not row.invited_call_sid:
                        frappe.enqueue("abenext_merchant.support.voice_auto_task.process_event",root_call_sid=row.root_call_sid,reason="Missed Call",enqueue_after_commit=True)
                elif row.status=="Waiting" and not row.conference_sid:
                    matches = client.conferences.list(friendly_name="aripay-"+row.root_call_sid,limit=5)
                    for cf in matches:
                        if cf.account_sid==provider["account_sid"] and cf.status in ("init","in-progress") and any(p.call_sid==row.root_call_sid for p in client.conferences(cf.sid).participants.list()):
                            frappe.db.set_value(DOCTYPE,row.name,"conference_sid",cf.sid)
                            break
                elif row.status=="Inviting" and not row.invited_call_sid and row.conference_sid and row.assigned_agent:
                    # Recover only a uniquely identifiable existing participant.
                    cf = client.conferences(row.conference_sid).fetch()
                    if cf.account_sid!=provider["account_sid"] or cf.friendly_name!="aripay-"+row.root_call_sid:
                        continue
                    matches = []
                    for member in client.conferences(cf.sid).participants.list():
                        if member.call_sid==row.root_call_sid:
                            continue
                        leg = client.calls(member.call_sid).fetch()
                        if leg.account_sid==provider["account_sid"] and leg.to=="client:"+identity(row.assigned_agent):
                            matches.append(leg.sid)
                    if len(matches)==1:
                        frappe.db.set_value(DOCTYPE,row.name,"invited_call_sid",matches[0])
                    # No match is ambiguous: retain reservation, never blindly redial.
                elif row.status=="Inviting" and row.invited_call_sid:
                    leg = client.calls(row.invited_call_sid).fetch()
                    if leg.account_sid!=provider["account_sid"] or leg.to!="client:"+identity(row.assigned_agent):
                        continue
                    if leg.status in ("busy","failed","no-answer","canceled","completed"):
                        frappe.db.set_value(DOCTYPE,row.name,{"status":"Waiting","assigned_agent":None,"invited_call_sid":None})
                    elif leg.status=="in-progress" and row.conference_sid:
                        members = client.conferences(row.conference_sid).participants.list()
                        if any(p.call_sid==leg.sid and p.status=="connected" for p in members) and any(p.call_sid==row.root_call_sid for p in members):
                            from abenext_merchant.support.voice_session_events import register
                            business=frappe.db.get_value(DOCTYPE,row.name,"business_number")
                            register(client,provider,cfg,row.root_call_sid,row.conference_sid,leg.sid,row.root_call_sid,row.assigned_agent,business)
                            frappe.db.set_value(DOCTYPE,row.name,"status","Connected")
                frappe.db.commit()
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title="Voice queue reconciliation failed")
