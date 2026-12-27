import json
from pathlib import Path
import frappe
from werkzeug.wrappers import Response
from abenext_merchant.support.voice_settings import operational_settings

@frappe.whitelist(allow_guest=True,methods=["GET"])
def manifest():
    name=operational_settings()["dialer_name"]
    data=json.loads((Path(__file__).resolve().parents[1]/"public"/"voice"/"manifest.webmanifest").read_text())
    data.update(name=name,short_name=name[:24])
    return Response(json.dumps(data),content_type="application/manifest+json",headers={"Cache-Control":"no-cache"})
