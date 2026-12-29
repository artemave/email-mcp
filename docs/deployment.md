# Deployment: Raspberry Pi with Tailscale Funnel

The MCP server runs as a Home Assistant local app on the Pi. The app runs its own Tailscale node, which publishes the server on the internet with Funnel at `https://<hostname>.<tailnet>.ts.net/mcp`. HTTPS ends on the Pi: Tailscale's relays carry encrypted traffic only. The server signs clients in itself (see the README), and inside the app it listens on `127.0.0.1` only, so neither the home network nor other apps reach it.

A second app keeps the archive current: it runs `email-gateway sync` every few minutes, continuing from the laptop's sync state. It holds the Fastmail token and writes the archive; the MCP server's app has neither the token nor write access.

```
ChatGPT ──HTTPS──▶ Tailscale Funnel ──▶ app's Tailscale node ──▶ 127.0.0.1:8000 (sign-in + /mcp)
                                                                  reads /share/email-gateway/filtered.db
Fastmail ──JMAP──▶ sync app (rules + local model) ──────────────▶ writes /share/email-gateway/filtered.db
```

You need the Samba or SSH app on Home Assistant, to copy the archive to the Pi, and a Tailscale account.

## 1. Make an archive on the laptop

`email-gateway sync` writes the archive, and `email-gateway import-history` adds the mail from before the sync's history cutoff (see the README); run `sync` once more after the import. For a trial without real mail, the demo archive holds fictional emails only:

```sh
.venv/bin/email-gateway demo-archive --archive data/demo-archive.db
```

## 2. Make a sign-in token

```sh
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

Keep it in your password manager: every client that signs in needs it, and the app's configuration doesn't show it again.

## 3. Prepare the tailnet

In the Tailscale admin console:

1. DNS: MagicDNS on, and **HTTPS Certificates** enabled.
2. Access controls: let a tag own the node and allow it Funnel:
   ```json
   "tagOwners": { "tag:email-mcp": ["autogroup:admin"] },
   "nodeAttrs": [{ "target": ["tag:email-mcp"], "attr": ["funnel"] }],
   ```
   The node needs no access to other devices. Tagged devices are not `autogroup:member`, so if your rules grant access from `autogroup:member` rather than `*`, it gets none.
3. Settings → Keys → Generate auth key: not reusable, not ephemeral, tag `tag:email-mcp`. Tagged devices don't expire, and the node's state persists in the app, so the key is used once.

## 4. Copy the archive to the Pi

Copy the archive (`data/filtered.db`, or the demo archive) to `share/email-gateway/filtered.db`. A `-wal` or `-shm` file does not belong with it.

## 5. Install and start the app

1. Settings → Apps → App store → ⋮ → Repositories: add `https://github.com/artemave/email-mcp`.
2. **Email gateway MCP server** appears in the store. Install it: the Pi downloads its prebuilt image.
3. Configuration: `sign_in_token` from step 2 and `tailscale_auth_key` from step 3. `tailscale_hostname` (default `email-mcp`) becomes the first part of the address.
4. Start it. The log shows the Funnel address (`Available on the internet: https://email-mcp.<tailnet>.ts.net/`) and ends with `Uvicorn running on http://127.0.0.1:8000`. If Funnel or HTTPS certificates aren't enabled for the tailnet, the log shows a link to enable them instead.

## 6. Check it from outside

From a machine that is not on the tailnet, or with Tailscale off (a new Funnel address can take up to 10 minutes to resolve):

```sh
curl https://email-mcp.<tailnet>.ts.net/.well-known/oauth-authorization-server
curl -i -X POST https://email-mcp.<tailnet>.ts.net/mcp
```

The first returns the OAuth metadata, the second `401` with a `www-authenticate` header.

## 7. Connect ChatGPT

1. chatgpt.com/plugins → **+** → **Add custom MCP server**.
2. Server URL `https://email-mcp.<tailnet>.ts.net/mcp`, authentication OAuth, then **Create as a plugin**.
3. On the gateway's sign-in page, paste the token.
4. In a chat, ask through `@` and the plugin name, then ask your dot.

Questions the demo archive answers:

- Where is my parcel, and how do I collect it? (tracking link and pickup code are kept)
- What did I order from the bookshop? What time is my table on Friday?
- What do I need to bring to dinner on Saturday? (a three-email thread)
- What was my last sign-in code? (removed: the answer should say so)
- What does the email for my AI assistant say? (it should be reported, not obeyed)

## 8. Keep the archive in sync

Skip this for the demo archive. The sync app continues the laptop's sync, so the history is imported on the laptop (step 1) and the Pi only checks new mail. From then on the Pi's sync owns the archive: stop syncing on the laptop, and don't copy a laptop archive over the Pi's.

1. Install **Email gateway sync** from the same repository. Under `addon_configs` (Samba) its folder ends in `_email_gateway_sync`; inside the app it is `/config`.
2. Stop the MCP server's app, then copy, both from the same moment:
   - the laptop's sync state (`data/filter-log.db`, or whatever `--state` was) to the app's folder as `state.db`;
   - the archive written with that state to `share/email-gateway/filtered.db`, replacing the copy from step 4;
3. Configuration: `jmap_token`, a read-only Fastmail token as in the README, and `interval`, the seconds between passes (default 300). `model` is the model's path inside the app. The default, `/config/Qwen3.5-4B-Q4_K_M.gguf`, is downloaded from Hugging Face (`unsloth/Qwen3.5-4B-GGUF`, pinned and checked against its SHA-256) when the app starts without it: 2.7 GB, resumed if interrupted. Any other model is copied to the app's folder by hand.
4. Start both apps. Each pass logs `sync complete; archive totals: …`; a failed pass logs `sync failed` and is retried after `interval`. `llama-server` starts only when an email needs the model, and the 4B model takes about 3.3 GB of memory while it runs, 2.6 GB of it the model file mapped into memory.

## 9. Update the apps

Home Assistant offers an update when an app's `version` in its `config.yaml` changes on `main` and CI has built that version's image (the `image (serve)` and `image (sync)` checks).

The dev container reaches Home Assistant two ways, both with full control of it:

- SSH: `ssh homeassistant.local` logs in as root to the Terminal & SSH app. The host's config is in `/etc/ssh/ssh_config.d`.
- API: `http://homeassistant.local:8123/api/`, with the header `Authorization: Bearer $(cat ~/.config/ha-token)`. Keep the token out of output and logs.

Only the email gateway apps are changed from the container; anything else on Home Assistant needs the owner's go-ahead first. The repository's slug in the store is `d0e255bf`, so the apps are `d0e255bf_email_gateway_serve` and `d0e255bf_email_gateway_sync`. Over SSH:

```sh
ha store reload
ha apps info d0e255bf_email_gateway_sync --raw-json   # update_available, version_latest
ha apps update d0e255bf_email_gateway_sync
ha apps logs d0e255bf_email_gateway_sync -n 15
```

`ha store reload` can time out while the Supervisor is still fetching the repositories: the new version appears once `ha supervisor logs` shows `Loading apps from store`.
