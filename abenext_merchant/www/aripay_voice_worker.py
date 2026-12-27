import frappe

def get_context(context):
    frappe.local.response["headers"] = {"Service-Worker-Allowed":"/app","Cache-Control":"no-store"}
    context.no_cache=1
