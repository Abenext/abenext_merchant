# Existing task validation integration

The read-only guard endpoint checks a request-local server flag, explicit site gate, Administrator execution context inside safe_exec, current unique merchant binding, eligible assignee, signed-inbox event identity and deterministic Issue/Communication provenance. It refuses duplicate source Issue links. It does not create records or set flags. A direct HTTP request has no trusted execution context. Do not use client-supplied doc.flags as authorization.

The private existing Before Save Server Script must call abenext_merchant.support.guard_api.whatsapp_intake_allowed only in the new WhatsApp branch. Leave Email, Manual, recurrence and assignment logic unchanged. Do not enable site flags until the installed Frappe version, sandbox call, worker context, rollback, concurrent creation and all existing private scripts have been exercised in staging. Missing guard implementation must fail closed. No new schema and no bench migrate.

Synthetic unit tests do not demonstrate actual Frappe runtime compatibility. Actual provider credentials, background worker, notifications, ratings and media/calling are not delivered by this change.