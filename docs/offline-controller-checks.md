# Offline controller smoke checks

Use the approved private controller directory as input to a standalone Python process, not Bench execute:

```sh
python -m abenext_merchant.migration.verify_candidates --directory /path/to/private/controllers
```

Only run trusted, reviewed candidate code. The tool verifies all four source hashes, then invokes controller functions with synthetic documents and a mocked Frappe module. It does not initialize a real database, register hooks or enable messaging. The eight smoke scenarios cover checklist and completion behavior, unauthorized assignment rejection, query conditions, empty sharing, and two negative email intake cases.

These are deliberately narrow checks; they are not a sandbox, SQL execution test, end-to-end permissions test, positive email flow test or production approval. Test direct document access, share creation/removal, recurring tasks, verified ratings, report access, and event ordering on an isolated staging site before activation. A live production site is not a substitute for staging.
