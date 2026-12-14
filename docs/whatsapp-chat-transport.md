# Master Data chat transport

This release provides authenticated chat-history and text-send RPCs, disabled by default. No new Frappe DocTypes, fields, hooks or pages. The existing floating popup is not wired to these RPCs yet.

New inbound events bind to a uniquely matched merchant when received; old/unbound or ambiguous events are deliberately excluded. History checks current merchant access and contact identity and scopes to the configured provider number. Text sending additionally checks write permission and a verified recent inbound timestamp. Outside the 24-hour service window it refuses free-form sends; approved templates are not implemented.

The outbound ledger claims a client-generated request ID before network I/O. It will not automatically retry ambiguous provider results or interrupted sends. A separate reconciliation workflow is required before any retry; never create a fresh request ID to retry an uncertain send. The response distinguishes accepted, rejected and uncertain, and does not claim delivery before verified status events. This storage is single-host and requires secure retention, backups and review of concurrency and privacy before live use.

Configuration flags merchant_whatsapp_chat_enabled and merchant_whatsapp_send_enabled are independently disabled unless explicitly set. The Graph API version must be configured server-side. No tokens are sent to the browser. Test Frappe RPC authentication, per-document permissions, real provider webhooks, consent/opt-out handling, delivery ordering, network failure recovery and the popup in isolated staging before enabling. Calling, attachments, unread tracking, automatic bot execution and automatic task creation are not included. No bench migrate needed.
