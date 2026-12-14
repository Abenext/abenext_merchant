"""Bench-only deployment readiness report, without reading or returning secrets."""


def status():
    import frappe
    from .readiness import readiness
    base=readiness()
    flag=lambda k: frappe.conf.get(k) in (1,"1",True)
    base["flags"]={k:flag("merchant_whatsapp_"+k+"_enabled") for k in
                   ("ingress","chat","send","task_bridge","bot_review","bot_execute","worker","notifications","ratings","media")}
    base["graph_version_configured"]=bool(frappe.conf.get("merchant_whatsapp_graph_version"))
    base["limitations"]={
        "legacy_task_guard_review_required":True,
        "automatic_bot_execution_implemented":True,
        "notification_delivery_implemented":True,
        "rating_write_implemented":True,
        "media_transfer_implemented":True,
        "calling_implemented":False,
        "approved_templates_implemented":False}
    return base
