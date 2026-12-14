# Combined runtime release (disabled by default)

- Worker: run Bench-only abenext_merchant.support.worker.tick periodically (e.g. a dedicated frappe-owned cron or systemd timer), after isolated validation. No Frappe scheduler migration required. Separate worker, bot_execute, ingress, chat, send, task_bridge flags required. Existing durable claims and process lock prevent automatic retries.
- Status updates: polls existing WhatsApp Merchant Follow Up Task records, only verified origin, recent support request and open service window; explicit notifications flag required. One notice per task/status; no approved-template sends yet. No email/Manual task changes. Do not use for marketing.
- Ratings: exact reply to accepted completion message; verify merchant/number, task and rating range. A private existing Before Save script branch must call guard_api.whatsapp_rating_allowed only for new verified rating writes. Do not enable until that branch and actual Frappe save semantics are tested.
- Attachments: opt-in merchant-scoped download/send endpoints, allowlisted media types, 10 MiB cap, verified media identity, fixed provider host, no redirects, mandatory clamscan. Fails closed without scanner. Browser integration and actual provider testing required; no public files. Ogg/Opus supported as audio attachment, not a browser recording feature. No template-based media.
- Provider: configure verified business number and eligible default assignee in existing Merchant Support Settings, phone number ID, Graph version, token, app secret and webhook verify token privately on server. provider.check is read-only and returns only booleans; no activation. Never put credentials in GitHub or chat. Do not enable ingress or send until provider verification, test sender and privacy/retention review.
- Voice calling remains unimplemented: provider/country eligibility, consent, signaling, browser WebRTC/audio infrastructure and tested call routing required. Do not claim calling or video works.

Suggested isolated tests: normal Email and Manual task saves; signed webhook and duplicate; actual automatic task creation; exact-reply rating; no cross-merchant attachments; scanner missing/failure; interrupted sends; worker lock; STOP/START. All flags off by default. No new Frappe fields, DocTypes or dashboards. No bench migrate. Do not install a production cron or enable flags until staging validation.

Bench commands (read-only unless feature flags are enabled):
bench --site SITE execute abenext_merchant.support.activation.status
bench --site SITE execute abenext_merchant.support.provider.check
bench --site SITE execute abenext_merchant.support.worker.tick
