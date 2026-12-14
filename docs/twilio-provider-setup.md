# Twilio provider foundation — AriPay CRM

RingCentral PR #19 is not a prerequisite. Existing WhatsApp (Meta) flags and the existing Master Data and Merchant Follow Up Task remain untouched. No migration, new DocTypes, outgoing traffic, or porting action.

1. Create or select AriPay's Twilio account/subaccount at https://console.twilio.com/. Keep RingEX active during porting. Check the current number's portability in the console; a temporary test number is optional.
2. Run as the bench owner from apps/abenext_merchant:

       python3 scripts/configure_twilio.py --bench ~/frappe-bench --site crm.ariipay.com

   The Account SID and Auth Token are entered without terminal echo. Enter the PN SID and international number only once present in the same account. The script uses read-only GETs to verify the account and optionally the number. It writes credentials only after successful verification, under the existing private site directory (0700 directory, 0600 file); restrict site backups as well. Do not send credentials in chat, commit them, or expose the private directory. The Auth Token is powerful and must be secured. Subsequent live SDK work should use scoped API keys where supported.
3. Check without writing credentials:

       python3 scripts/configure_twilio.py --bench ~/frappe-bench --site crm.ariipay.com --check

   Or use the Administrator-only Bench method abenext_merchant.support.twilio_provider.status. Output is limited to booleans and sanitized error codes. Voice/SMS capability does not establish registration, live routing, billing readiness, or WhatsApp sender approval.

Next phases: server-issued short-lived Voice SDK tokens and signed TwiML webhooks with strict authorized test-number allowlists; browser phone with explicit dialing and incoming opt-in; signed WhatsApp webhook with separate sender onboarding and deduplication; CRM call/message history and follow-up tasks after test validation. Use the official Twilio Voice JavaScript SDK and webhook validation helpers. Register the first WhatsApp sender with Twilio Self Sign-up. Non-Twilio numbers can be eligible if they receive OTP. Do not port until the user approves a verified cutover plan. This release is read-only, not a live integration.
