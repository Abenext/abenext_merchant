app_name = "abenext_merchant"
app_title = "Abenext Merchant"
app_publisher = "Abenext"
app_description = "Merchant management, CRM and smart support"
app_email = ""
app_license = "Proprietary"
required_apps = ["erpnext"]

# No legacy automation is replaced by the initial installation.
fixtures = []

# Desk-wide incoming WhatsApp test-call notice.
app_include_js = ["/assets/abenext_merchant/js/merchant_incoming_call.js"]

# Persistent test phone is mounted on the existing Master Data form.
doctype_js = {"Master Data": "public/js/merchant_twilio.js"}
