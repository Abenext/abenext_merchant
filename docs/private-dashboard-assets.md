# Private dashboard and report assets

After capturing reviewed metadata, use the optional Bench-only preparation command:

```sh
bench --site <SITE> execute abenext_merchant.migration.prepare_assets.prepare_assets --kwargs '{"review_name":"merchant-review-EXAMPLE"}'
bench --site <SITE> execute abenext_merchant.migration.prepare_assets.verify_live_metadata --kwargs '{"review_name":"merchant-review-EXAMPLE"}'
```

The first command verifies hashes and extracts exact text assets into numbered folders in a new site-private directory. Every folder also retains the original metadata JSON and the output manifest records file hashes and notification enabled status. The second command compares current metadata with the original capture; a changed record requires recapture and review, not an automatic overwrite.

No files are published to web assets, no SQL or JavaScript is executed, no notifications are sent, and no database metadata or hooks are modified. Extraction is not deployment. Keep raw content out of public Git. Before eventual deployment, review all scripts and templates, verify workspace references, validate query filters and access controls, and test notification recipients and conditions on isolated staging. A private repository or reviewed public-safe implementation is required for source control of proprietary customizations.
