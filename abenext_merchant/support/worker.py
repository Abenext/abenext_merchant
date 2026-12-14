"""Bench-only periodic worker. No migration or Frappe scheduler records required."""
from .executor import enabled, run_once, exclusive
from .inbox import open_store
from .lifecycle import run_notices


def tick():
    import frappe
    if frappe.session.user!="Administrator":
        raise PermissionError("Administrator required")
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
