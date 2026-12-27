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
    response.record(action=url,method="POST",max_length=operational_settings()["voicemail_max_seconds"],play_beep=True)
    response.hangup()
    return xml_response(response)

@frappe.whitelist(allow_guest=True,methods=["POST"])
def finished():
    from twilio.twiml.voice_response import VoiceResponse
    provider,cfg,form = request_data("finished",module="voice_voicemail")
    root = sid(form.get("CallSid"),"CA")
    recording = sid(form.get("RecordingSid"),"RE")
    if frappe.db.exists(DOCTYPE,{"root_call_sid":root,"voicemail_consent":1}):
        frappe.db.set_value(DOCTYPE,root,"voicemail_recording_sid",recording)
        frappe.enqueue("abenext_merchant.support.voice_auto_task.process_event",root_call_sid=root,reason="Voicemail",enqueue_after_commit=True)
    response = VoiceResponse()
    response.hangup()
    return xml_response(response)
