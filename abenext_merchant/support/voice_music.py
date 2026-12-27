"""Music TwiML endpoint; never accepts a caller-supplied media URL."""
import frappe
from abenext_merchant.support.voice_webhooks import request_data, xml_response
from abenext_merchant.support.voice_settings import operational_settings
from abenext_merchant.support.voice_conference import audio_url

def music_response(endpoint, kind):
    from twilio.twiml.voice_response import VoiceResponse
    request_data(endpoint, module="voice_music")
    settings = operational_settings()
    response = VoiceResponse()
    url = settings.get(kind+"_music_url")
    if settings.get(kind+"_music_enabled") and url:
        try:
            response.play(audio_url(url),loop=1)
        except ValueError:
            response.pause(length=30)
    else:
        response.pause(length=30)
    return xml_response(response)

@frappe.whitelist(allow_guest=True,methods=["POST"])
def hold():
    return music_response("hold","hold")

@frappe.whitelist(allow_guest=True,methods=["POST"])
def transfer():
    return music_response("transfer","transfer")

@frappe.whitelist(allow_guest=True,methods=["POST"])
def queue():
    return music_response("queue","queue")
