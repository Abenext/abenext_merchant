import json
import frappe
from werkzeug.wrappers import Response
from abenext_merchant.support.voice_settings import operational_settings

@frappe.whitelist(allow_guest=True,methods=["GET"])
def manifest():
    name=operational_settings()["dialer_name"]
    data={"id":"/app?aripay_voice=1","name":name,"short_name":name[:24],"start_url":"/app?aripay_voice=1","scope":"/app","display":"standalone","background_color":"#101216","theme_color":"#101216","icons":[{"src":"/assets/abenext_merchant/voice/icon.svg","sizes":"any","type":"image/svg+xml","purpose":"any"}]}
    return Response(json.dumps(data),content_type="application/manifest+json",headers={"Cache-Control":"no-cache"})
