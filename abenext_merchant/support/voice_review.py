import frappe
from abenext_merchant.support.voice_history import DOCTYPE

def run_pending():
    from abenext_merchant.support.voice_access import settings
    from abenext_merchant.support.voice_settings import operational_settings
    from abenext_merchant.support.voice_auto_task import create_for_call
    provider,cfg=settings()
    opts=operational_settings()
    if not opts.get("auto_unreviewed_task") or not frappe.db.exists("DocType",DOCTYPE):
        return
    cutoff=frappe.utils.add_to_date(frappe.utils.now_datetime(),minutes=-opts["review_timeout_minutes"])
    rows=frappe.get_all(DOCTYPE,filters={"call_status":"completed","review_status":"Pending","started_at":["<=",cutoff]},fields=["name"],limit_page_length=100,order_by="started_at asc")
    for item in rows:
        try:
            with frappe.cache().lock("aripay-review-"+item.name,timeout=60,blocking_timeout=5):
                row=frappe.get_doc(DOCTYPE,item.name)
                if row.review_status!="Pending" or row.call_status!="completed" or not row.started_at:
                    continue
                ended=frappe.utils.add_to_date(row.started_at,seconds=max(0,row.duration_seconds or 0))
                if ended>cutoff:
                    continue
                assignment=cfg.get("agents",{}).get(row.agent,{})
                if assignment.get("enabled") is not True or row.business_number not in assignment.get("numbers",[]):
                    continue
                create_for_call(row.call_sid,row.customer_number,row.agent,"Unreviewed Call")
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title="Unreviewed call follow-up failed")
