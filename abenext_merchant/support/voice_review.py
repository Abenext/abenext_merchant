import frappe
from abenext_merchant.support.voice_history import DOCTYPE

def run_pending():
    from abenext_merchant.support.voice_access import settings
    from abenext_merchant.support.voice_settings import operational_settings
    from abenext_merchant.support.voice_auto_task import create_for_call
    try:
        provider,cfg=settings()
    except (OSError,ValueError):
        return
    opts=operational_settings()
    if not opts.get("auto_unreviewed_task") or not all(frappe.db.exists("DocType", name) for name in
        (DOCTYPE, "Merchant Follow Up Task", "Abenext Pending Merchant Identification")):
        return
    cutoff=frappe.utils.add_to_date(frappe.utils.now_datetime(),minutes=-opts["review_timeout_minutes"])
    rows=frappe.db.sql("""select c.name from `tabAbenext Voice Call` c
        where c.call_status=%s and c.review_status=%s and c.started_at<=%s
        and not exists (select 1 from `tabMerchant Follow Up Task` t
            where t.task_name=concat(%s,c.call_sid))
        and not exists (select 1 from `tabAbenext Pending Merchant Identification` p where p.call_sid=c.call_sid)
        order by c.started_at asc,c.name asc limit 100""",("completed","Pending",cutoff,"Call follow-up "),as_dict=True)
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
                result=create_for_call(row.call_sid,row.customer_number,row.agent,"Unreviewed Call")
                if result.get("status") in ("Unmatched","Needs merchant selection","Needs assignment"):
                    from abenext_merchant.support.voice_unmatched import remember
                    remember(row.call_sid,row.customer_number,row.business_number,"Unreviewed Call: "+result["status"])
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title="Unreviewed call follow-up failed")
