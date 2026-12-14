"""Bench-only periodic worker. No migration or Frappe scheduler records required."""
from .executor import enabled, run_once, exclusive
from .inbox import open_store
from .lifecycle import run_notices


def tick():
    import frappe
    if frappe.session.user!="Administrator":
        raise PermissionError("Administrator required")
    # Cleanup is independent of live worker flags, but does not create a call.
    # Only touch the private database if call signaling was previously configured.
    if frappe.conf.get("merchant_whatsapp_call_test_recipient"):
        from .call_runtime_api import reap_expired
        reap_expired()
    if not enabled(frappe.conf,"worker"):
        return {"enabled":False}
    # Separate explicit gates ensure installing the worker cannot activate it.
    result=run_once(limit=10)
    if not result.get("enabled") or result.get("results",{}).get("uncertain"):
        return {"enabled":True,"bot":result,"notices":"held"}
    private_dir=frappe.get_site_path("private")
    db=open_store(private_dir)
    try:
        with exclusive(private_dir):
            notices=run_notices(frappe,db)
        return {"enabled":True,"bot":result,"notices":notices}
    finally:
        db.close()
