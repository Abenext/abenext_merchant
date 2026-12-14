# Combined WhatsApp support automation readiness

Use existing Merchant Follow Up Task and Merchant Task Management only. No new Frappe schema or page.

This update provides a durable review-only conversation queue, opt-out, confirmed state transitions, task update and rating plans, safe media metadata normalization, and a Bench readiness report. It deliberately does not send replies or modify production tasks. Plans and confirmations are not proof of external delivery.

Run bench --site <site> execute abenext_merchant.support.activation.status. It exposes flags and readiness only, never credentials. Do not enable production flags just to test. Stage pending events only on an isolated test site using merchant_whatsapp_bot_review_enabled and the Bench-only stage_pending function. No scheduler installed.

Remaining activation blockers: verified provider number and credentials; default eligible support user; private task validation currently rejects WhatsApp provenance; review and test a narrow trusted server-side guard; ensure actual unique source_issue and rollback; durable executor with per-thread ordering and confirmed sends; opt-out enforcement for staff and background sends; approved notification templates and consent; rating persistence with verified reply reference; media transfer with size limits, private access and malware scanning; official voice calling eligibility, signaling and audio infrastructure. Video calling is not promised by this implementation. Do not expose provider credentials or media URLs.

Test all changes on staging with a test number, then explicitly enable individual features. Existing Email and Manual workflows are unchanged. No bench migrate required.