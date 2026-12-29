# Production release gates

Do not enable voice until all gates pass. No separate server is required.

- Back up site database and private files; keep credentials outside Git.
- Install compatible Twilio Python SDK and bundle the official browser SDK locally.
- Verify account, all assigned numbers, application and signed HTTPS webhooks.
- Validate permissions, incoming/outgoing calls, merchant identification and task creation.
- Multi-device gate: sign in as one agent on two browsers/devices; race outgoing and incoming acceptance, verify only one reservation wins, idle heartbeat/unregister cannot clear the owner, and the non-owner ignores (not globally rejects) incoming calls. Verify hangup releases the reservation, queue routing skips the busy agent, and stale reservations expire. Deploy server and browser assets together; older browser assets cannot authorize outgoing calls. Test background suspension/network loss and provider-leg reconciliation before enabling live calls; browser leases are not proof that a provider leg has terminated.
- Verify provider-side busy checks for incoming and outgoing legs, ringing/queued legs, current outgoing root exclusion and timeout fail-closed behavior. Confirm call-list visibility/latency under load; Twilio list responses may lag real-time status. Test queue dispatch racing a browser call claim.
- Recovery gate: switch Wi-Fi/network, expire tokens, suspend/resume tabs, and force SDK unregistration. Verify bounded retry delay, single registration attempt, no automatic redial, SDK call reconnect events, and no release of an active or unknown provider leg. Confirm terminal conferences clear stale workload without deleting history; validate recovery after refresh separately (live media is not restored across reload).
- Test warm transfer with customer on hold and private consultation, blind transfer after verified target join, busy/offline target, rejected/no-answer target, cancellation and prior hold restoration. Recording must stop before inviting a new agent; recording restart is blocked during transfer. Ambiguous invitation or partial handover requires reconciliation; never blindly redial. Direct outgoing conference live verification remains a release blocker.
- Transfer recovery: run explicit voice_install schema update for transfer_journal before using controls. Test restart/Redis eviction, interrupted ownership commit, source participant deletion failure, target hangup and cancellation recovery. Uncertain invitations without a verified target SID require manual reconciliation; do not redial.
- Complete conference ownership, hold/resume, warm/blind transfer, queue and routing.
- Outgoing conference is opt-in via private conference_outgoing_enabled; explicit voice_install migration required. Verify signed join/customer callbacks, REST leg persistence before answer, no duplicate REST call on retries, conference termination, transferred-agent behavior, and history/recording association. Ambiguous REST creation requires manual reconciliation. Validate consent acceptance/denial/timeout and agent consent before recording.
- PWA: verify /aripay-call/ serves the public launcher and /aripay-call/sw.js is served with JavaScript MIME type (configure exact web-server route if Frappe does not serve this raw file). Confirm install scope, login redirect, Android/iOS install, microphone access, offline launcher, safe-area layout, and no caching of ERP pages, API responses or credentials. Launcher opens the authenticated Desk dialer outside its own worker scope; standalone Desk integration and background/locked-screen incoming calls are not guaranteed.
- Validate consent, recording access, history and dashboard.
- Security gate: verify invalid signatures, wrong account and client identity, stale ownership after transfer, consent refusal replay, disabled agents, token response cache headers, and invalid webhook base URL. Static unit tests do not replace Frappe/Twilio integration or independent security review.
- Confirm existing WhatsApp and CRM regression checks.
- Only after approval, enable voice and explicitly set live_calls true in private configuration.
- Rollback: disable voice, restore previous webhook configuration and previous app release. Do not delete call history.

Current branch is incomplete; this checklist is not a claim of readiness.
