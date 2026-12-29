import frappe
from frappe.model.document import Document
from abenext_merchant.support.merchant_portal import account_number, MAX_MERCHANTS
from abenext_merchant.support.voice_crm import normalize_number

class AbenextMerchantPortalAccess(Document):
    def validate(self):
        self.cell_number = normalize_number(self.cell_number)
        if not self.cell_number:
            frappe.throw("Enter a valid international cell number.")
        ids = [r.master_data for r in self.merchants]
        if not ids or len(ids) > MAX_MERCHANTS or len(set(ids)) != len(ids):
            frappe.throw("Select 1 to 100 distinct approved Master Data records.")
        if not self.enabled:
            return
        if account_number(self.portal_user) != self.cell_number:
            frappe.throw("The portal user's unique mobile number must match.")
        for name in ids:
            if normalize_number(frappe.db.get_value("Master Data", name, "cell_number")) != self.cell_number:
                frappe.throw("Every approved merchant must match the verified cell number.")
