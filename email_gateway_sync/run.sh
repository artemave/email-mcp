#!/bin/sh
set -eu
option() { jq -r ".$1 // empty" /data/options.json; }

JMAP_TOKEN="$(option jmap_token)"
export JMAP_TOKEN
interval="$(option interval)"
model="$(option model)"

if [ "$model" = /config/Qwen3.5-4B-Q4_K_M.gguf ] && [ ! -f "$model" ]; then
  echo "downloading the model to $model" >&2
  curl -fL --retry 5 -C - -o "$model.part" \
    https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/e87f176479d0855a907a41277aca2f8ee7a09523/Qwen3.5-4B-Q4_K_M.gguf
  echo "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4  $model.part" | sha256sum -c -
  mv "$model.part" "$model"
fi

# One process per pass, so a failed pass (Fastmail unreachable, say) is retried rather than ending the app.
while true; do
  email-gateway sync --state /config/state.db --archive "$(option archive)" --model "$model" \
    || echo "sync failed; retrying in ${interval}s" >&2
  sleep "$interval"
done
