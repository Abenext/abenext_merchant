# Private customization review

This optional administrator-only command captures explicitly selected metadata records to a new permission-restricted directory under the site's private folder. It is not a migration or fixture import. It does not enable or disable scripts or send notifications.

```sh
bench --site <SITE> execute abenext_merchant.migration.capture.capture_customizations --kwargs '{"records":{"Report":["Exact Report Name"]}}'
```

Review the manifest counts, missing records and failures. Raw JSON may include confidential implementation, defaults and identifiers. Keep the entire review directory off public Git and out of support chats. Inspect and sanitize on the authorized server before preparing application code. Never export customer or transaction records as fixtures.

For conversion, rehearse on staging, preserve permissions and IDs, avoid duplicate hooks, and use an approved rollback plan. This capture tool does not require a schema migration.
