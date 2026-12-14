# Merchant support channel foundation

The app contains pure request routing, status update planning, rating validation, Meta Cloud API signature and challenge verification, and a read-only settings audit. No hooks, public webhook endpoint, network sending, queue, schema changes or live intake are registered by this release.

```sh
bench --site <SITE> execute abenext_merchant.support.readiness.readiness
```

Email uses the existing dedicated incoming Email Account configured to append to Issue. A verified sender, unique registered merchant match and eligible default assignee are mandatory. A sender address by itself is not authentication; validate trusted mail gateway authentication and thread linkage. Do not enable the legacy intake automatically.

WhatsApp assumes the official Meta Cloud API. The provider-specific parser authenticates raw POST bytes and checks the destination phone number ID. The menu choices are Report an Issue and Talk to Support. The current task schema and legacy completion guard cannot yet accept native WhatsApp task provenance; a reviewed controller change and durable inbound/outbound ledger are required before connection. In-payload duplicate filtering and deterministic keys are not durable idempotency. Store keys with unique constraints, atomically claim events, and use an outbox with retry reconciliation before sending. Never publish credentials in Git or return them from readiness checks.

Next: staging integration, verified inbound identity, durable deduplication, conversation state, authenticated webhook endpoint, approved message templates, consent and delivery tracking, verified rating correlation, and human handoff. Keep customer messaging disabled until authorized tests pass. No SLA or portal work is included.
