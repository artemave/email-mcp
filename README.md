# email-gateway

Gives AI agents read-only access to a Fastmail archive with authentication secrets filtered out. This repository currently contains the JMAP retrieval CLI, the classification pipeline (deterministic rules plus a local model), and the sync into a searchable SQLite archive.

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

## Databases

- **Archive** (`--archive`, created with mode 0640): only sanitised emails, with an FTS5 index over subject, body, sender and recipients. Display names in which the rules find anything are dropped, keeping the address. Written only by `sync` in WAL mode; the MCP server opens it read-only (`ArchiveReader`), and can read while `sync` writes.
- **Sync state** (`--state`, mode 0600): the JMAP sync position, the history cutoff, and the decision for every processed email, including why withheld emails were withheld. Never exposed to the MCP server.
- **Raw store** (`fetch --db`): unfiltered emails for evaluation only; `sync` does not use it.

## Mailbox exclusion

An email is eligible only if it belongs to at least one mailbox and none of its mailboxes is excluded. Excluded mailboxes are those with role `junk`, `trash`, `drafts` or `scheduled` (Fastmail's send-later queue), plus any folder nested beneath them. Roles, not names, identify them. Fetching fails if `junk`, `trash` or `drafts` is missing; `scheduled` is provider-specific and optional.

Exclusion, and the history cutoff, are applied three times: in the `Email/query` filter, on a metadata-only `Email/get` before bodies are requested, and again on the full `Email/get` result.

The raw store holds unfiltered email. It is for laptop-side evaluation only and is never exposed to the MCP server.
