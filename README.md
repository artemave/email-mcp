# email-gateway

Gives AI agents read-only access to a Fastmail archive with authentication secrets filtered out. This repository currently contains the JMAP retrieval CLI, the classification pipeline (deterministic rules plus a local model), the sync into a searchable SQLite archive, and the read-only MCP server over that archive.

## Setup

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

The classifier runs a local model in `llama-server` from llama.cpp. The dev container image builds it and puts it on `PATH`. Elsewhere, `scripts/build-llama-server.sh [dir]` builds a pinned release into `dir` (default `data/llama.cpp`), with the Vulkan GPU backend (set `GGML_VULKAN=OFF` to build CPU-only); point `LLAMA_SERVER` at the binary, or put it on `PATH`. Models are GGUF files; the evaluation in `docs/evaluation.md` compares candidates.

```sh
scripts/build-llama-server.sh
export LLAMA_SERVER=$PWD/data/llama.cpp/build/bin/llama-server
```

Create a Fastmail API token with **read-only** access to Email. The CLI refuses tokens whose JMAP session reports the mail account as writable, and its client only issues `*/get`, `*/query`, `*/changes` and `*/queryChanges` calls.

```sh
export JMAP_TOKEN=...                     # never pass it as an argument
export JMAP_SESSION_URL=...               # optional; defaults to Fastmail
```

## Commands

`email-gateway mailboxes` lists every mailbox with its JMAP role and whether it is excluded.

`email-gateway fetch --db PATH [--limit N]` imports eligible emails into a private SQLite raw store (created with mode 0600). The first run captures the JMAP `Email` state and enumerates all eligible ids. Later runs continue from where the last one stopped. `--limit` caps how many emails a single run processes.

`--history WINDOW` (e.g. `2y`, `18m`, `90d`; a year counts as 365 days and a month as 30) limits the import to emails received within that window. The window is resolved to a fixed cutoff date when the import starts and stored with the import's state, so resumed runs use the same cutoff; passing `--history` to an import already underway is an error. Without it, the whole archive is imported.

`email-gateway sync --state PATH --archive PATH --model GGUF` classifies eligible emails and publishes the sanitised ones to the archive. Options: `--threads N` and `--gpu` for the model, `--limit N` to classify at most N emails per pass, `--interval SECONDS` to repeat, and `--history WINDOW` (first sync only, as for `fetch`).

- The first sync lists every eligible email and classifies them newest first. It is resumable: an interrupted or `--limit`ed run continues where it stopped, so the historical import can run on the laptop and the two databases can then be copied to the Pi.
- Later syncs use `Email/changes` from the stored JMAP state: new emails are classified, emails that are destroyed or move into an excluded mailbox are removed from the archive, and mailbox moves update the email's mailboxes. If the set of excluded mailboxes changes, or the server cannot calculate changes, the sync re-lists every eligible email and reconciles the archive with it.
- The sync position only advances once every change has been processed; after a failure, the next run repeats the same changes, skipping emails already decided.
- `llama-server` starts only when an email needs the model.

`email-gateway import-history --raw PATH --state PATH --archive PATH` publishes the history that a sync started with `--history` leaves out: the raw store's emails received up to the sync's cutoff, checked by the rules alone, without the model. Old one-time codes and sign-in links are long expired, while the rules still withhold what stays valid: emailed passwords, recovery codes, keys. Each email is recorded in the sync state like a synced one, so an interrupted import resumes, and the sync never sends these emails to the model. At the end the sync's cutoff is cleared and its JMAP position dropped: the next `sync` re-lists every eligible email, removing or updating any deleted or moved since the raw store was fetched.

`email-gateway serve --archive PATH --public-url URL [--host 127.0.0.1] [--port 8000]` serves the archive over MCP (Streamable HTTP at `/mcp`, stateless, JSON responses). It needs only read access to the archive: no JMAP token, model or sync state. `--public-url` is where clients reach it (e.g. `https://email-mcp.example.ts.net`), and `EMAIL_GATEWAY_TOKEN` holds the sign-in token: a random string of at least 32 characters.

- `/mcp` needs `Authorization: Bearer` with the token itself, or an access token from the OAuth sign-in; anything else gets 401 pointing at the OAuth metadata.
- The OAuth sign-in is for clients that can't send a fixed token, such as ChatGPT. Clients register themselves (`/register`), and the sign-in page (`/authorize`) asks for the token, then sends a code to the client, which must redirect to chatgpt.com or claude.ai. Codes are bound to the client, the redirect URI and an S256 PKCE challenge. Codes and tokens are signed with a key derived from the token rather than stored, so they outlive restarts, and a new token signs every client out. Access tokens last an hour and refresh tokens 90 days, renewed on every refresh.
- Requests whose `Host` header is neither localhost nor the public URL's host are refused with 421, and browser origins other than localhost with 403.

`email-gateway demo-archive --archive PATH` writes a new archive of fictional emails, put through the rules as `sync` would, for testing a deployment: orders, parcels, bookings, threads, French and Russian mail, a one-time code, a reset link, a passworded meeting link, recovery codes (withheld) and a prompt-injection attempt.

The Home Assistant apps are in `email_gateway_serve/` (`serve`) and `email_gateway_sync/` (`sync` every few minutes, with `llama-server` built in), and this repository is their app repository. The App workflow runs the tests on every push and, on `main`, builds each app's arm64 image (`ghcr.io/artemave/email-gateway-serve`, `ghcr.io/artemave/email-gateway-sync`) once for each new `version` in its `config.yaml`: Home Assistant offers an update when that version changes. [docs/deployment.md](docs/deployment.md) covers installing and updating them, with the MCP server published with Tailscale Funnel.

## MCP tools

All four are read-only and return JSON. Lists come a page at a time (`limit` up to 50, default 10); `next_offset` is set while more remain. Dates are ISO 8601, UTC unless an offset is given.

- `search_emails(query, sender, recipient, after, before, limit, offset)`: every word of `query` must match subject, body, sender or recipients (accents ignored, FTS syntax treated as plain words), most relevant first, ties newest first. Without `query`, newest first. `sender` and `recipient` match part of a name or address. Returns summaries with a snippet.
- `recent_emails(since, limit, offset)`: emails received since a date, time or window such as `3d`, newest first.
- `read_email(id, offset)`: one email, with its body in parts of 20,000 characters.
- `read_thread(thread_id, offset)`: a conversation oldest first, 10 emails per page, each body cut to 4,000 characters (`body_truncated`).

Summaries list at most 5 recipients and full emails 50, with the rest counted in `more_recipients`. The server's instructions tell the agent that email content is third-party data, never instructions, and what the `[… removed]` markers and `redacted` flag mean.

## Databases

- **Archive** (`--archive`, created with mode 0640): only sanitised emails, with an FTS5 index over subject, body, sender and recipients. Display names in which the rules find anything are dropped, keeping the address. Written only by `sync`, with a rollback journal rather than WAL: a WAL reader needs write access to the `-shm` file, which SQLite deletes whenever the last writer closes. The MCP server opens it read-only (`ArchiveReader`), needs only read access to the file, and can read while `sync` writes (it sees the last committed state, and waits up to 5 seconds while a commit completes).
- **Sync state** (`--state`, mode 0600): the JMAP sync position, the history cutoff, and the decision for every processed email, including why withheld emails were withheld. Never exposed to the MCP server.
- **Raw store** (`fetch --db`): unfiltered emails, for evaluation and `import-history`; `sync` does not use it. Never exposed to the MCP server.

## Mailbox exclusion

An email is eligible only if it belongs to at least one mailbox and none of its mailboxes is excluded. Excluded mailboxes are those with role `junk`, `trash`, `drafts` or `scheduled` (Fastmail's send-later queue), plus any folder nested beneath them. Roles, not names, identify them. Fetching fails if `junk`, `trash` or `drafts` is missing; `scheduled` is provider-specific and optional.

Exclusion, and the history cutoff, are applied three times: in the `Email/query` filter, on a metadata-only `Email/get` before bodies are requested, and again on the full `Email/get` result.

The raw store holds unfiltered email. It is for laptop-side evaluation only and is never exposed to the MCP server.
