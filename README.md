# email-gateway

Gives AI agents read-only access to a Fastmail archive with authentication secrets filtered out. This repository currently contains the JMAP retrieval CLI and the classification pipeline (deterministic rules plus a local model).

## Setup

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

The classifier runs a local model in `llama-server` from llama.cpp. `scripts/build-llama-server.sh` builds a pinned release into `data/llama.cpp` (with the Vulkan GPU backend; set `GGML_VULKAN=OFF` to build CPU-only). Point `LLAMA_SERVER` at the binary, or put it on `PATH`. Models are GGUF files; the evaluation in `docs/evaluation.md` compares candidates.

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

## Mailbox exclusion

An email is eligible only if it belongs to at least one mailbox and none of its mailboxes is excluded. Excluded mailboxes are those with role `junk`, `trash`, `drafts` or `scheduled` (Fastmail's send-later queue), plus any folder nested beneath them. Roles, not names, identify them. Fetching fails if `junk`, `trash` or `drafts` is missing; `scheduled` is provider-specific and optional.

Exclusion, and the history cutoff, are applied three times: in the `Email/query` filter, on a metadata-only `Email/get` before bodies are requested, and again on the full `Email/get` result.

The raw store holds unfiltered email. It is for laptop-side evaluation and import only and is never exposed to the MCP server.
