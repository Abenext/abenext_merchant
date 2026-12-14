# Voice recording and deployment

No new DocTypes, fields, pages, scheduler hooks or schema migration.

The recording upload accepts browser Ogg/Opus, WebM or MP4 audio only on the recording flag. It scans the original, transcodes locally into short Ogg/Opus audio, then uses existing scanned media sending, recipient permission and customer-service-window checks. Limit: 120 seconds, 2 MiB original. Install maintained FFmpeg and ClamAV with updated signatures and verify process confinement and actual provider compatibility on staging. Audio is sent as a supported audio attachment, not promised to display as a native WhatsApp PTT bubble. Never automatically start the microphone.

The read-only call permission endpoint uses Meta call_permissions and never creates a call. The business number's country and eligibility, provider consent, inbound signaling, SDP/media transport, WebRTC audio and termination handling must be configured and tested before real calls. No call or video is enabled by this release.

Worker installer: from the app directory, as bench owner, run
python3 scripts/install_whatsapp_worker.py --bench ~/frappe-bench --site SITE
for dry-run. Add --install to explicitly install one current-user cron entry. Add --remove to remove just this job. Does not change flags. Ensure cron daemon is running and bench is on PATH; use operating-system monitoring for failures. Existing manual worker lock and durable claims apply. Do not enable worker until staging test passes.

Activation: configure business number and default support assignee in existing Merchant Support Settings; store Meta phone ID, Graph API version, token, app secret and webhook verification token privately in site_config (never GitHub or chat). Verify number via provider.check, verify signed challenge and incoming messages, check activation.status. All live flags remain off. Calling requires separate real signaling implementation, not just permission checks. 
