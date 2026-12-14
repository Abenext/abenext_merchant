"""Private, read-only provider verification; never activates sending."""
import re
from .chat_store import registered_number


def check():
    import frappe
    import requests
    if frappe.session.user!="Administrator":
        raise PermissionError("Administrator required")
    number=registered_number(frappe.db.get_single_value("Merchant Support Settings","whatsapp_business_number"))
    phone=str(frappe.conf.get("merchant_whatsapp_phone_number_id") or "")
    version=str(frappe.conf.get("merchant_whatsapp_graph_version") or "")
    token=frappe.conf.get("merchant_whatsapp_access_token")
    if not number or not re.fullmatch(r"[0-9]{1,32}",phone) or not re.fullmatch(r"v[0-9]{1,3}\.[0-9]{1,2}",version) or not isinstance(token,str) or not token:
        return {"configured":False,"verified":False,"calling_implemented":False}
    try:
        response=requests.get(f"https://graph.facebook.com/{version}/{phone}",
            params={"fields":"id,display_phone_number"},headers={"Authorization":"Bearer "+token},
            timeout=(5,15),allow_redirects=False)
        if response.status_code!=200:
            return {"configured":True,"verified":False,"calling_implemented":False}
        data=response.json()
        return {"configured":True,"verified":str(data.get("id"))==phone and
          registered_number(data.get("display_phone_number"))==number,"calling_implemented":False}
    except (requests.RequestException,ValueError,TypeError):
        return {"configured":True,"verified":False,"calling_implemented":False}
