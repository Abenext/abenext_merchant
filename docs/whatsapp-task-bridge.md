# Existing Merchant Follow Up Task integration

The bridge adds no DocType, field, page or dashboard. It reads a signed event previously stored in the private inbox, matches the registered cell or business phone to exactly one Master Data document, and checks the default agent. The existing Merchant Follow Up Task remains the target.

The Bench-only preview returns a minimal routing result without exposing customer message or contact details. The optional reviewed task writer is independently disabled by default. It uses deterministic Issue and Communication identifiers and the existing unique source_issue field. It refuses conflicting provenance and rolls back its database savepoint on failure. It is not a public RPC or automatic bot worker. No commit, external send or scheduler is added.

Do not enable the task bridge on production. The existing customer-source controller rejects WhatsApp, and the writer deliberately preserves that guard. An isolated staging review must add a narrowly scoped trusted server-side flag check to the private controller, verify the flag, Issue and Communication provenance, ensure normal Email and Manual rules remain unchanged, and test Frappe insert naming, permissions, unique indexes, concurrent retries, notification side effects and rollback. A site without these tests is not ready for task writes. Do not bypass validation with db_set or direct SQL.

Text events require explicit operator review until conversation state and customer bot execution are completed. This release does not add automated task creation, replies, or live chat history.