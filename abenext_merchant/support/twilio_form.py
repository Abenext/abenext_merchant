"""Native Single DocType shell; credentials never become document fields."""
import frappe

DOCTYPE = "Abenext Twilio Settings"
TABS = (("account","Account"),("calling","Calling"),("numbers","Calling Numbers"),("agents","Agent Assignment"),("whatsapp","WhatsApp"),("connection","Connection Status"))

def schema():
    fields=[]
    for key,label in TABS:
        fields.extend([dict(fieldname=key+"_tab",label=label,fieldtype="Tab Break"),
            dict(fieldname=key+"_panel",label=label,fieldtype="HTML")])
    return fields

def install_schema():
    if frappe.session.user!="Administrator":
        frappe.throw("Administrator required",frappe.PermissionError)
    if frappe.db.exists("DocType",DOCTYPE):
        doc=frappe.get_doc("DocType",DOCTYPE)
        if not doc.custom or not doc.issingle or doc.module!="Abenext Merchant":
            frappe.throw("Existing Twilio Settings ownership conflict")
        for f in schema():
            if not any(row.fieldname==f["fieldname"] for row in doc.fields):
                doc.append("fields",f)
        if doc.has_value_changed("fields"):
            doc.save()
        return
    frappe.get_doc(dict(doctype="DocType",name=DOCTYPE,module="Abenext Merchant",
        custom=1,issingle=1,fields=schema(),permissions=[dict(role="System Manager",read=1,write=1)])).insert()
