app_name = "abenext_merchant"
app_title = "Abenext Merchant"
app_publisher = "Abenext"
app_description = "Merchant management, CRM and smart support"
app_email = ""
app_license = "Proprietary"
required_apps = ["erpnext"]

fixtures = []

app_include_css = ["/assets/abenext_merchant/css/aripay_voice_mobile.css"]

app_include_js = [
    "voice_sdk.bundle.js",
    "/assets/abenext_merchant/js/merchant_incoming_call.js",
    "/assets/abenext_merchant/js/smart_voice.js",
    "/assets/abenext_merchant/js/smart_voice_entry.js",
    "/assets/abenext_merchant/js/whatsapp_desk.js",
    "/assets/abenext_merchant/js/twilio_settings.js",
    "/assets/abenext_merchant/js/voice_voicemail.js",
    "/assets/abenext_merchant/js/voice_unmatched.js",
    "/assets/abenext_merchant/js/voice_history.js",
    "/assets/abenext_merchant/js/voice_dashboard.js",
]

# Gated by private voice configuration; scheduler cadence is not a precise timeout.
scheduler_events = {"daily":["abenext_merchant.support.voice_notifications.remind_due_tasks"],"cron":{"* * * * *":["abenext_merchant.support.voice_queue_worker.run_pending","abenext_merchant.support.voice_review.run_pending","abenext_merchant.support.voice_history_events.reconcile_completed_queue","abenext_merchant.support.twilio_whatsapp_voice.reconcile_pending"]}}

# Load the standalone status renderer only for its Desk page.
page_js = {"abenext-agent-live-status": "public/js/voice_agent_status.js"}
