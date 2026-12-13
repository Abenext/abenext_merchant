# Abenext Merchant

A Frappe / ERPNext v15 application foundation for merchant management, CRM, smart support and automation.

Version 0.1.0 is a non-disruptive starter. It does not replace existing database customizations, create merchant tasks, send messages or change permissions.

## Development

Use an authorized staging Bench, take a full site backup, and verify compatibility before installing or migrating any live site.

```sh
bench get-app --branch main https://github.com/Abenext/abenext_merchant.git
bench --site <SITE> install-app abenext_merchant
```

## Security

This public repository contains generic application code only. Keep deployment-specific configuration, customer records, credentials, raw exports, private migration allowlists and internal documentation outside Git. No production deployment is authorized by this starter.

## Validation

```sh
python -m compileall -q abenext_merchant
python -m unittest discover -s tests -v
```

Proprietary software; public source visibility does not grant a license to redistribute or use it.
