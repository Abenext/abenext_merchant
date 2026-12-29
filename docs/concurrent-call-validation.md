# Three-agent calling validation

This branch addresses the confirmed local single-call restriction for Meta WhatsApp test calls and improves diagnosis of Twilio Dialer reservation failures. It does not change agent assignments, settings screens, existing live-mode gates, provider capacity or recording consent. The existing Twilio Dialer is already scoped per agent; its live busy root cause is not yet confirmed.

## Staging only

- Record the deployed branch and commit; back up the database and private call stores. Use an isolated staging site, finish active calls, and stop old workers before switching code. Do not run mixed versions of the WhatsApp call store. The legacy unique index is replaced automatically; existing call rows are retained.
- For WhatsApp tests, set the existing explicit recipient allowlist in private site configuration with `merchant_whatsapp_call_test_recipients` as a JSON array of up to three authorized international test numbers belonging to unambiguous Master Data records. The old single-recipient setting remains a fallback. All existing permissions, opt-out and provider call-permission checks still apply.
- For Twilio, use three distinct authorized ERP users with separate browser sessions, each assigned the same verified business number, and three distinct authorized customer destinations. Existing test/live restrictions still apply. Confirm the provider account supports three concurrent independent conversations.
- Start three calls one at a time without disconnecting the preceding ones, then repeat with concurrent requests. Verify independent media, per-agent call IDs, correct caller ID and history. End one call and verify the other two remain connected. Repeat for inbound and mixed inbound/outbound calls; check same-agent multi-device exclusion.
- WhatsApp permits three active reservations per business number; the fourth must be denied locally until a slot is confirmed released. Unknown provider outcomes continue to hold a slot for reconciliation. The Twilio code retains its existing user-scoped limit (one call per agent); it does not introduce an account-wide three-call cap.
- If Twilio rejects a reservation, inspect the site-specific `abenext_voice` log for `Call reservation denied` or `Outgoing denied`, including the sanitized reason; inspect the failed call SID and Twilio error code in the authorized Twilio console. Do not publish customer numbers, logs, tokens or credentials. Do not disable fail-closed checks to bypass an unknown provider response.

## Release gates

Run all repository tests, including `test_call_signals.py`, `test_incoming_calls.py` and `test_voice_provider_busy.py`, and existing Voice validation and Source checks. Verify the above staging scenarios before production rollout. The changes do not establish successful live calls. On rollback, finish or reconcile all active WhatsApp calls before restoring the previous single-call index/version; never delete history just to clear slots.
