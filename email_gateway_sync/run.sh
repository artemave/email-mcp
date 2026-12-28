#!/bin/sh
set -eu
option() { jq -r ".$1 // empty" /data/options.json; }

JMAP_TOKEN="$(option jmap_token)"
export JMAP_TOKEN
interval="$(option interval)"

# One process per pass, so a failed pass (Fastmail unreachable, say) is retried rather than ending the app.
while true; do
  email-gateway sync --state /config/state.db --archive "$(option archive)" --model "$(option model)" \
    || echo "sync failed; retrying in ${interval}s" >&2
  sleep "$interval"
done
