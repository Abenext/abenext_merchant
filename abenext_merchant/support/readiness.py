"""Read-only Bench readiness audit; returns booleans, not secrets or addresses."""


def readiness():
    import frappe
    settings = frappe.get_single("Merchant Support Settings")
    mailbox = settings.get("support_email_account")
    account = frappe.db.get_value("Email Account", mailbox, ["enable_incoming", "append_to"], as_dict=True) if mailbox else None
    assignee = settings.get("default_assigned_to")
    eligible = bool(assignee and frappe.db.exists("User", {"name": assignee, "enabled": 1, "user_type": "System User"})
                    and (assignee == "Administrator" or frappe.db.exists("Has Role", {
                        "parent": assignee, "parenttype": "User", "role": ["in", ["Ariipay", "System Manager"]]})))
    return {"email": {"mailbox_selected": bool(mailbox),
                      "incoming_enabled": bool(account and account.enable_incoming),
                      "append_to_issue": bool(account and account.append_to == "Issue"),
                      "intake_setting_enabled": bool(settings.get("email_intake_enabled")),
                      "customer_updates_setting_enabled": bool(settings.get("customer_email_updates")),
                      "ratings_setting_enabled": bool(settings.get("customer_email_ratings"))},
            "whatsapp": {"business_number_selected": bool(settings.get("whatsapp_business_number")),
                         "phone_number_id_configured": bool(frappe.conf.get("merchant_whatsapp_phone_number_id")),
                         "app_secret_configured": bool(frappe.conf.get("merchant_whatsapp_app_secret")),
                         "verify_token_configured": bool(frappe.conf.get("merchant_whatsapp_verify_token")),
                         "access_token_configured": bool(frappe.conf.get("merchant_whatsapp_access_token"))},
            "eligible_default_assignee": eligible, "live_channel_installed_by_this_module": False}
