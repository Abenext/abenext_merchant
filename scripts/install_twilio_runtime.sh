#!/usr/bin/env bash
set -euo pipefail
if [ "$EUID" -eq 0 ]; then echo "Run as frappe bench owner, not root"; exit 1; fi
app="$(cd "$(dirname "$0")/.." && pwd)"
bench="$(cd "$app/../.." && pwd)"
test -x "$bench/env/bin/python"
test -d "$app/abenext_merchant/public/js"
"$bench/env/bin/python" -m pip install 'twilio==9.14.0'
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
(cd "$tmp" && npm pack --ignore-scripts --registry=https://registry.npmjs.org '@twilio/voice-sdk@2.18.3')
tar -xOf "$tmp/twilio-voice-sdk-2.18.3.tgz" package/dist/twilio.min.js > "$tmp/twilio.min.js"
test -s "$tmp/twilio.min.js"
node --check "$tmp/twilio.min.js"
install -m 0644 "$tmp/twilio.min.js" "$app/abenext_merchant/public/js/twilio-voice-sdk.min.js"
echo "Twilio Python and browser SDK installed. Live flags unchanged."
