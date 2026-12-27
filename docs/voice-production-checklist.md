# Production release gates

Do not enable voice until all gates pass. No separate server is required.

- Back up site database and private files; keep credentials outside Git.
- Install compatible Twilio Python SDK and bundle the official browser SDK locally.
- Verify account, all assigned numbers, application and signed HTTPS webhooks.
- Validate permissions, incoming/outgoing calls, merchant identification and task creation.
- Complete conference ownership, hold/resume, warm/blind transfer, queue and routing.
- Validate consent, recording access, history and dashboard.
- Confirm existing WhatsApp and CRM regression checks.
- Only after approval, enable voice and explicitly set live_calls true in private configuration.
- Rollback: disable voice, restore previous webhook configuration and previous app release. Do not delete call history.

Current branch is incomplete; this checklist is not a claim of readiness.
