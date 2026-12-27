"""Opt-in voicemail. Recordings remain in Twilio; no public recording URLs."""
import frappe
from abenext_merchant.support.voice_settings import operational_settings
from abenext_merchant.support.voice_webhooks import request_data,xml_response
from abenext_merchant.support.voice_conference import sid,audio_url
from abenext_merchant.support.voice_queue_state import DOCTYPE

def consent_prompt(cfg):
    from twilio.twiml.voice_response import VoiceResponse
    response = VoiceResponse()
    url = audio_url(cfg.get("public_base_url","").rstrip("/")+"/api/method/abenext_merchant.support.voice_voicemail.consent")
    response.gather(num_digits=1,action=url,method="POST",timeout=8).say(operational_settings()["voicemail_consent_announcement"])
    response.hangup()
    return response

@frappe.whitelist(allow_guest=True,methods=["POST"])
def consent():
    from twilio.twiml.voice_response import VoiceResponse
    provider,cfg,form = request_data("consent",module="voice_voicemail")
    response = VoiceResponse()
    root = sid(form.get("CallSid"),"CA")
    if not operational_settings()["voicemail_enabled"] or form.get("Digits")!="1" or not frappe.db.exists(DOCTYPE,{"root_call_sid":root,"status":"Expired"}):
        response.hangup()
        return xml_response(response)
    frappe.db.set_value(DOCTYPE,root,"voicemail_consent",1)
    url = audio_url(cfg.get("public_base_url","").rstrip("/")+"/api/method/abenext_merchant.support.voice_voicemail.finished")
    response.say("Please leave your message after the tone.")
    response.record(action=url,method="POST",max_length=operational_settings()["voicemail_max_seconds"],play_beep=True,recording_status_callback=cfg["public_base_url"].rstrip("/")+"/api/method/abenext_merchant.support.voice_voicemail.recording_completed",recording_status_callback_method="POST",recording_status_callback_event="completed")
    response.hangup()
    return xml_response(response)

@frappe.whitelist(allow_guest=True,methods=["POST"])
def finished():
    from twilio.twiml.voice_response import VoiceResponse
    provider,cfg,form = request_data("finished",module="voice_voicemail")
    root = sid(form.get("CallSid"),"CA")
    # Recording availability is established only by the verified completion callback.
    response = VoiceResponse()
    response.hangup()
    return xml_response(response)

@frappe.whitelist(allow_guest=True,methods=["POST"])
def recording_completed():
    from twilio.rest import Client
    provider,cfg,form=request_data("recording_completed",module="voice_voicemail")
    root=sid(form.get("CallSid"),"CA")
    rec=sid(form.get("RecordingSid"),"RE")
    if form.get("RecordingStatus")!="completed" or not frappe.db.exists(DOCTYPE,{"root_call_sid":root,"voicemail_consent":1}):
        return {"accepted":False}
    recording=Client(provider["account_sid"],provider["auth_token"]).recordings(rec).fetch()
    if recording.account_sid!=provider["account_sid"] or recording.call_sid!=root or recording.status!="completed":
        frappe.throw("Recording mismatch",frappe.PermissionError)
    with frappe.cache().lock("aripay-voicemail-recording-"+root,timeout=60,blocking_timeout=5):
        existing=frappe.db.get_value(DOCTYPE,root,"voicemail_recording_sid")
        if existing and existing!=rec:
            frappe.throw("Recording mismatch",frappe.PermissionError)
        frappe.db.set_value(DOCTYPE,root,"voicemail_recording_sid",rec)
        frappe.enqueue("abenext_merchant.support.voice_auto_task.process_event",root_call_sid=root,reason="Voicemail",enqueue_after_commit=True)
        frappe.db.commit()
    return {"accepted":True}
