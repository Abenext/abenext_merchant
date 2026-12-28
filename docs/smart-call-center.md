# Abenext Smart Call Center

## Phase 1: secure voice foundation
Reuse the private Twilio provider configuration. Add separate API key credentials and TwiML application SID, never commit secrets. Issue short-lived Voice SDK tokens only to authenticated, enabled, explicitly assigned agents. Validate Twilio signatures against the configured public HTTPS URL and original form parameters. Reject unauthorized destinations and caller IDs; start with explicit test destinations. No SMS or porting changes.

## Merchant and agent routing
Resolve normalized Cell Number and Business Phone Number from Master Data, with explicit selection for ambiguous matches. Verify actual fieldnames before implementation. Agents may have multiple assigned Twilio numbers; a number may be shared by multiple agents. Enforce assignments server-side. Support simultaneous independent sessions, merchant-assigned agent, round robin, ring-all and queue policies. Track availability and atomic call claims.

## Conference controls
Use isolated per-call conferences, authenticated participant controls, hold/resume, warm and blind transfer. Configure licensed corporate hold, transfer and queue audio; requested UI defaults are enabled for all three and 60% volume (actual audio level requires asset normalization). Recording requires applicable consent, restricted playback and retention policy. Validate recording callbacks and deduplicate provider events.

## CRM integration
Add global dialer, incoming popup, merchant call history, notes and Create Task using existing Merchant Task Management permissions and verified schema. Do not alter existing WhatsApp or task workflows. Record agent, merchant, direction, timestamps, duration and provider call identifiers.

## Release gates
Unit tests for authorization, signature validation, number normalization, routing and callback idempotency; staging tests for simultaneous calls, hold, transfer, recording and task creation. No live enablement until credentials, public webhook and routing are verified. This document is a plan, not an implemented calling service.

## Branding migration
On a backed-up isolated staging site, stop voice traffic and workers before running `bench --site SITE execute abenext_merchant.support.voice_install.install`. This renames existing custom voice DocTypes in place, refuses duplicate old/new schemas, and updates legacy default dialer names. Keep existing PWA routes and provider/cache identifiers for compatibility. Validate record counts, links, settings and live test calls before enabling production.

## Abenext Call Center workspace
The explicit voice installer creates a native Desk workspace for System Managers with shortcuts to calling, records, follow-ups and settings. Existing same-module public workspace edits are preserved. It does not grant additional DocType permissions or activate calling; agents continue using their permission-checked navbar controls. Verify the workspace on Frappe v15 staging after schema migration.

## Desk provider configuration
System Managers can use the Twilio Configuration menu on Abenext Call Center Settings. The account and voice dialogs validate provider ownership and save secrets in existing owner-only private JSON files (not encrypted at rest). Use HTTPS; never share request logs or backups containing credentials. Configure Twilio incoming and outgoing POST callback URLs shown in Connection Status before enabling test calling. Test mode restricts calls to explicit test destinations, disables conference flags and never activates unrestricted live calls. WhatsApp settings are stored disabled only; Twilio messaging transport and sender verification are not implemented. Existing Meta WhatsApp runtime is unchanged. Floating phone icon is displayed at the bottom right, offset to leave space for the AI launcher for managers and authorized agents, and workspace launch displays an error when calling is unavailable.

## Floating WhatsApp inbox
A green WhatsApp launcher sits to the left of the phone launcher. It shows up to 100 recent uniquely bound merchant conversations, filtered through current Master Data permissions, and a per-user unread count for those conversations. The existing Meta WhatsApp chat and send gates remain unchanged; the new UI does not activate sending. Twilio WhatsApp transport is not connected. Validate bottom-right alignment with the installed AI theme, current role permissions, and chat behavior on staging before rollout.

## Separate Twilio settings form
Run the explicit voice installer on a backed-up staging site to create the Abenext Twilio Settings Single DocType and add its Workspace shortcut without replacing existing customization. The Account, Calling, Calling Numbers, Agent Assignment, WhatsApp and Connection Status tabs use the existing manager-only RPCs. Credentials are entered into transient controls, not stored as DocType fields. Existing private JSON configuration remains unchanged until a manager explicitly saves a section. Secrets are never prefilled; non-secret identifiers can be reloaded. The normal Call Center Settings form keeps operational settings and a link to the new form. Test calling still requires verified callbacks, agent assignment and an authorized test destination. WhatsApp transport is pending.
