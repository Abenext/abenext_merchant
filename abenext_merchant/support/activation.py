"""Bench-only deployment readiness report, without reading or returning secrets."""


def status():
    import frappe
    from .readiness import readiness
    base=readiness()
    flag=lambda k: frappe.conf.get(k) in (1,"1",True)
    base["flags"]={k:flag("merchant_whatsapp_"+k+"_enabled") for k in
                   ("ingress","chat","send","task_bridge","bot_review","bot_execute","worker","notifications","ratings","media","recording","calling_check","call_signaling","call_browser","call_incoming")}
    base["graph_version_configured"]=bool(frappe.conf.get("merchant_whatsapp_graph_version"))
    import shutil
    base["dependencies"]={"clamscan":bool(shutil.which("clamscan")),"ffmpeg":bool(shutil.which("ffmpeg"))}
    base["limitations"]={
        "legacy_task_guard_review_required":True,
        "automatic_bot_execution_implemented":True,
        "notification_delivery_implemented":True,
        "rating_write_implemented":True,
        "media_transfer_implemented":True,
        "recording_backend_implemented":True,
        "calling_permission_check_implemented":True,
        "calling_test_signaling_implemented":True,
        "calling_browser_test_client_requires_live_validation":True,
        "incoming_call_test_backend_implemented":True,
        "calling_implemented":False,
        "approved_templates_implemented":False}
    return base
