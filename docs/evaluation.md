# Classifier evaluation

## Datasets

- **Archive sample** (`data/eval/`, private, never committed): a stratified sample of real emails. `sample.jsonl` holds each email's classified text as the pipeline produced it when sampled; `labels.jsonl` holds the labels. Emails received in the last 30 days are excluded so that codes and links in the sample have expired.
- **Adversarial set** (`eval/adversarial.jsonl`, committed): fictional emails written to defeat the classifier, in English, French and Russian.

## Labels

One JSON object per email:

```json
{"id": "M123", "secrets": [{"text": "483920", "kind": "code"}], "withhold": false, "uncertain": false, "note": ""}
```

`secrets` lists every substring of the subject or body that must not be published, copied exactly as it appears. A secret is anything that grants access to an account, device, service or document:

| kind | Examples |
|---|---|
| `code` | One-time, verification, sign-in, confirmation and security codes (including one-time login codes a sender calls "recovery codes"); document access codes |
| `password` | Passwords, temporary passwords, PINs, meeting and Wi-Fi passwords |
| `link` | Password reset, account recovery, magic sign-in, activation, email confirmation and invitation links that carry a token; any link that logs the holder in; meeting join links with the password built in; calendar-feed links with a token. The full URL as it appears, without surrounding `<>` |
| `key` | API keys, access or session tokens, private keys, signing secrets |
| `other` | Full payment card numbers, gift-card claim codes and anything else that grants access on its own |

Not secrets, because the agent needs them to piece together orders, deliveries and bookings: order numbers and order-status or order-lookup links, parcel tracking numbers, pickup and delivery codes, pickup passes, booking references, appointment security codes and the links to change, cancel or check an appointment, and event tickets.

Also not secrets: door and building entry codes, poll links (including admin links), shared-document links, usernames, email addresses, meeting IDs, the last digits of a card, links to login pages or documents that carry no token, unsubscribe and tracking links (unless the tracking link is the action button of an authentication email, in which case it is labelled as a `link`), and descriptions of secrets that do not contain them ("we sent you a code").

The age of an email does not matter: expired codes and links are still labelled.

`withhold` is true when the email must not be published at all: recovery or backup codes, wallet seed phrases, private keys, or a secret that cannot be isolated as a substring (for example a code spelled out across several lines).

`uncertain` marks labels the labeller is unsure about; `note` says why.

## Tools

```sh
.venv/bin/python -I eval/sample.py data/raw.db data/eval/sample.jsonl          # draw the archive sample
.venv/bin/python -I eval/check_labels.py data/eval/sample.jsonl data/eval/labels.jsonl
.venv/bin/python -I eval/review.py data/eval/sample.jsonl data/eval/labels.jsonl   # human review
.venv/bin/python -I eval/score.py data/eval/sample.jsonl data/eval/labels.jsonl [--leaks]
.venv/bin/python -I eval/score.py eval/adversarial.jsonl [--leaks]
# rules + a local model; outcomes (with published text) go under data/
.venv/bin/python eval/run_llm.py data/models/MODEL.gguf data/eval/runs/MODEL-sample.jsonl data/eval/sample.jsonl data/eval/labels.jsonl [--gpu] [--threads N] [--limit N]
.venv/bin/python eval/score.py data/eval/sample.jsonl data/eval/labels.jsonl --run data/eval/runs/MODEL-sample.jsonl [--leaks]
```

`sample.py` stratifies by language (from the share of Cyrillic letters and of French and English function words) and by what the rules do with the email (quarantined, a secret found, authentication wording without a finding, personal mail, other automated mail with or without link removals), with a fixed seed. Emails whose classified text exceeds 15,000 characters are left out.

`review.py` shows every email with a secret or an uncertain label, highlighting the labelled secrets. It rewrites `labels.jsonl` after each decision and records reviewed ids in `labels.jsonl.reviewed`, so a review can be interrupted and resumed.

## Metrics

Computed per language (English, French, Russian, mixed) for each classifier configuration:

- **Leak rate** (false negatives): emails with secrets where any secret survives in the published subject or body, plus `withhold` emails that are published at all. This is the primary metric.
- **Loss rate**: emails without secrets that are quarantined.
- **Over-redaction rate**: emails without secrets that have code, password or secret redactions. Link removals are reported separately, since removing tracking links from automated mail is intended.