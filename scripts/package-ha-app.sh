#!/bin/sh
# Assembles a Home Assistant local app (whose build context is its own folder) into dist/local_apps.
set -eu
ROOT="$(dirname "$0")/.."
OUT="$ROOT/dist/local_apps/email_gateway_serve"
rm -rf "$OUT"
mkdir -p "$OUT/app"
cp -r "$ROOT/homeassistant/email_gateway_serve/." "$OUT/"
cp "$ROOT/pyproject.toml" "$OUT/app/"
cp -r "$ROOT/src" "$OUT/app/"
find "$OUT/app" -name __pycache__ -prune -exec rm -rf {} + -o -name '*.egg-info' -prune -exec rm -rf {} +
echo "Wrote $OUT"
