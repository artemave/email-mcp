#!/bin/sh
set -eu
option() { jq -r ".$1 // empty" /data/options.json; }
socket=/run/tailscaled.sock
ts() { tailscale --socket="$socket" "$@"; }

tailscaled --tun=userspace-networking --statedir=/data/tailscale --socket="$socket" &
while [ ! -S "$socket" ]; do sleep 0.2; done
ts up --auth-key="$(option tailscale_auth_key)" --hostname="$(option tailscale_hostname)"
ts funnel --bg 8000
host="$(ts status --json | jq -r '.Self.DNSName | rtrimstr(".")')"

EMAIL_GATEWAY_TOKEN="$(option sign_in_token)"
export EMAIL_GATEWAY_TOKEN
exec email-gateway serve --archive "$(option archive)" --host 127.0.0.1 --port 8000 \
  --public-url "https://$host"
