# Private controller preparation

Prepare candidate Python wrappers from a hash-verified capture, using explicit Server Script names and local module names. Run via Bench as an authorized administrator. Outputs remain under the site's private directory, not the public repository.

```sh
bench --site <SITE> execute abenext_merchant.migration.prepare_controllers.prepare_controllers --kwargs '{"review_name":"merchant-review-EXAMPLE","mapping":{"Exact Script Name":"task_completion"}}'
```

Document-event candidates accept `doc, method=None`; permission-query candidates accept `user=None` and return conditions. The wrapper uses the requested user for permission queries, and a standard-library SHA-256 helper in place of the legacy script helper. All other logic remains subject to manual review. Compilation is not behavioral equivalence or a security audit.

No hooks are registered, no legacy scripts are disabled, and no database writes or mail are performed. The disabled status of each original is recorded, not changed. Do not import or deploy candidates automatically. Verify Frappe event ordering, direct document permissions, assignment shares, recurring tasks, and concurrency on a staging copy. Keep email intake disabled pending sender authentication, idempotency and rating validation.
