# Consolidated Twilio pilot

This release is deliberately limited to one consented test customer, uniquely matched to existing Master Data, and one enabled staff user. Existing WhatsApp/Email/Manual workflows and data are unchanged; no migration. It adds a separate persistent Twilio panel on Master Data (minimize preserves the registered phone). It implements phone register/refresh, explicit call preparation, incoming answer/reject, mute, end, call timer, signed terminal call history, SMS/WhatsApp text reception and explicit replies, durable deduplication, opt-out and 24h window for both channels, and a link to draft an existing Follow Up Task. No automatic calling, messages, recording or task save. Call notes, explicit consent-gated start/stop recording and authenticated inbound media downloads are implemented as optional pilot features. Hold/transfer, outgoing media/voice notes, automated task lifecycle, AI and multi-agent production routing are NOT implemented. Completed recording MP3 download and reviewed WhatsApp menu/task suggestions are optional. Provider acceptance, browser audio, SMS registration and WhatsApp sender approval need live verification. Unknown call/message outcomes deliberately block further pilot actions in that scope pending operator reconciliation; no retry/reset endpoint. For calls older than six minutes, the Administrator-only Bench command below can release a hold only after checking the parent Call SID with Twilio and confirming its terminal state. It makes no provider writes; duration is left unknown if not received via Dial action.

## One deployment

    cd ~/frappe-bench/apps/abenext_merchant
    git pull --ff-only upstream main
    bash scripts/install_twilio_runtime.sh
    cd ~/frappe-bench
    bench build --app abenext_merchant
    bench --site crm.ariipay.com clear-cache
    bench restart

The installer fetches pinned official Python 9.14.0 and Voice JS 2.18.3 packages into the existing bench and a local app asset. Review dependency compatibility and network/CSP/HTTPS requirements. Never use root. No bench migrate. If dependency install fails, stop before activation.

## Account and pilot settings

Create/select an AriPay Twilio account, verify ownership of the acquired voice/SMS number with configure_twilio.py. Keep RingEX running until porting confirmed. Use a test number first if needed. In Console create a Standard API Key (for Voice Access Tokens), TwiML App with Voice Request URL below, and configure the phone's inbound voice URL. Enter secrets locally using configure_twilio_pilot.py after configure_twilio.py. Confirm actual consent and current unique Master Data match. First WhatsApp sender: use Twilio Self Sign-up, approved sender must match business number for this pilot. Never share credentials; private file and backups require protection. Reconfiguring base account replaces pilot fields, so re-run pilot setup. Do not enable other Meta flags.

Use exact URLs, POST only, no trailing slash/query:
- TwiML app and test phone incoming Voice URL: https://crm.ariipay.com/api/method/abenext_merchant.support.twilio_api.voice
- Messaging inbound webhook (SMS/WhatsApp sender): https://crm.ariipay.com/api/method/abenext_merchant.support.twilio_api.message
- Dial action and message status URL are set by application code.
- Signature validation uses official Twilio RequestValidator and configured canonical HTTPS origin. Confirm real provider request and Frappe raw XML response before activation on a production number. No proxy host/header guessing.

Before activating any channel, run the Administrator-only read-only preflight:

    bench --site crm.ariipay.com execute abenext_merchant.support.twilio_preflight.status

It verifies the configured account and number, current test operator/merchant binding and exact POST routing for the TwiML App and incoming phone Voice/SMS URLs. A different application or trunk can override a phone's direct URL; do not activate if the relevant route check is false. Check the test number and fallback routing in Console manually. The output contains no credentials, phone numbers or customer identities. WhatsApp sender approval, Messaging Service routing, API key secret validity, billing/registration, actual provider signatures reaching the site, browser audio and live delivery still require separate checks. No provider writes, porting, automatic calls or messages are performed by preflight.

After validating settings and confirming a dedicated test phone (do not replace production voice routing), enable only one approved channel at a time:
    bench --site crm.ariipay.com set-config merchant_twilio_voice_enabled 1
    # or merchant_twilio_sms_enabled / merchant_twilio_whatsapp_enabled
    bench --site crm.ariipay.com clear-cache

Disable with corresponding flag 0. Active call/token lifetime can outlast flag changes; use End Call and Disable phone first. Confirm no Meta sender routing conflict. Messaging requires a recent inbound message and opt-in; WhatsApp templates not implemented. Delivery callbacks may arrive before outbound SID is saved; reconcile in Console. Signed call completion may be lost; the deliberate hold requires review, never edit/delete the private DB blindly. If status is uncertain, stop testing, check Console logs. Do not configure webhook on a production number until routing/fallback, CSRF/signature, timeouts and browser live tests pass. A disabled or unmatched incoming call is rejected, not silently forwarded. No number porting is performed.

References: https://www.twilio.com/docs/voice/sdks/javascript ; https://www.twilio.com/docs/usage/security ; https://www.twilio.com/docs/whatsapp/api ; https://www.twilio.com/docs/voice/twiml/dial .

Call recovery:

    bench --site crm.ariipay.com execute abenext_merchant.support.twilio_api.reconcile

The voice webhook also checks the live parent Call resource and timestamp before accepting an eligible request. Verify the actual Twilio SDK From field and provider creation timing with a dedicated test number; mismatches deliberately reject calls.

## Optional pilot controls

Call notes are saved in the private pilot database, scoped to the verified merchant, operator and call. Recording uses an explicit operator confirmation that every participant consented, a live provider-confirmed parent call, and a durable single-attempt claim. Enable `merchant_twilio_recording_enabled` only after appropriate consent/privacy procedures and verified test routing. The recording remains on Twilio; optional authorized completed MP3 download is available. Retention controls and streaming playback are not implemented. If start/stop is uncertain, review the Twilio Console, do not repeat automatically. The call history reflects the last control result, not final recording processing status. End Call also ends the call's recording. Media requires `merchant_twilio_media_enabled`, receives only signed exact Twilio media identities, and downloads through permission checks, strict size/type checks, ClamAV scan and attachment disposition. Redirects are refused; if Twilio returns CDN redirects, that media is not downloadable in this release. No public media links or outgoing uploads. Do not change production routing. Additional costs may apply.

## Reviewed support and recording download

Optional flag `merchant_twilio_support_menu_enabled` provides agent-reviewed WhatsApp reply suggestions and a draft of the existing Merchant Follow Up Task, only from the current verified inbound thread. No automatic task insert or reply, no customer financial data copied to the task. The user must review and save via existing rules; no legacy provenance override. Optional flag `merchant_twilio_recording_playback_enabled` permits a completed, consented recording to be downloaded as MP3 after current merchant permission and provider ownership/status checks, file size/type checks and ClamAV scan. The audio can be played locally. CDN redirects are deliberately refused and may prevent download in practice. No recording retention or AI transcription yet. Verify live before using either flag.

## Automatic support replies (optional, test only)

The existing installed WhatsApp worker cron can invoke the Twilio bot when its old Meta worker flag is off. No additional cron entry is required on a site where that worker was already installed. Alternatively run `bench --site crm.ariipay.com execute abenext_merchant.support.twilio_bot.tick` as Administrator. The bot is disabled by default; all of `merchant_twilio_whatsapp_enabled`, `merchant_twilio_support_menu_enabled` and `merchant_twilio_bot_enabled` must be explicitly enabled, with the legacy Meta worker, send and bot_execute flags off. Verify approved sender, dedicated test customer consent, and existing cron first. It responds only to a recent verified inbound menu request, uses fixed replies, a durable unique outbox claim, rechecks opt-out and permissions before dispatch, and never retries uncertain sends. A short dispatch race remains if STOP arrives after the final check. Callback/issue requests are queued privately for staff-reviewed task drafts; no automatic task insertion, lifecycle notification or guard bypass. A queued review expires after 24h; no task is claimed to exist. Do not use for production traffic until live tests pass. The existing worker heartbeat indicates command completion, not successful Twilio delivery.

## Automatic tasks and status notices (optional)

The existing CRM WhatsApp task guard now has a separate Twilio provenance branch for TW-I-/TW-C- records. It uses the existing Before Save invocation, requires Administrator worker context, exact signed-message-backed queue evidence, a fresh completed support request after an accepted prompt, unique current merchant match, and the existing default assigned user equal to the configured test operator. It uses native Issue, Communication and Merchant Follow Up Task insertion (no new fields/DocTypes and no bypass). Raw message content is not copied; staff read the original conversation. Task creation requires merchant_twilio_tasks_enabled in addition to WhatsApp/support_menu/bot flags. Optional merchant_twilio_notifications_enabled sends fixed Open/In Progress/Completed notices at most once per status, within the current customer-service window, only to the verified test customer. No automatic retry of uncertain task or notice operations, no customer rating update. While automatic task mode is enabled, the support draft action is disabled and the panel shows automatic task states instead. Previously saved manual tasks are not linked; reconcile earlier requests before enabling automatic mode. Review actual Frappe guard, task assignment and notification delivery on a dedicated test account before activation. Prior Meta task creation and notification logic remains unchanged.
