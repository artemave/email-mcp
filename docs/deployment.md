# Deployment: Raspberry Pi with Tailscale Funnel

The MCP server runs as a Home Assistant local app on the Pi. The app runs its own Tailscale node, which publishes the server on the internet with Funnel at `https://<hostname>.<tailnet>.ts.net/mcp`. HTTPS ends on the Pi: Tailscale's relays carry encrypted traffic only. The server signs clients in itself (see the README), and inside the app it listens on `127.0.0.1` only, so neither the home network nor other apps reach it.

```
ChatGPT ──HTTPS──▶ Tailscale Funnel ──▶ app's Tailscale node ──▶ 127.0.0.1:8000 (sign-in + /mcp)
                                                                  reads /share/email-gateway/filtered.db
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
