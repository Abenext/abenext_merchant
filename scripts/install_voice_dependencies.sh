#!/usr/bin/env bash
set -euo pipefail
cd "${1:?Pass bench directory}"
test -d apps/abenext_merchant
test -x env/bin/python
test "$(id -u)" != 0
env/bin/python -m pip install 'twilio>=9,<10'
cd apps/abenext_merchant
yarn add --exact @twilio/voice-sdk@2.12.3
cd ../..
bench build --app abenext_merchant
