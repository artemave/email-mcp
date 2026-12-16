# Deterministic rules

The rules layer (`src/email_gateway/rules.py`) inspects an email's normalised subject and body and returns spans to redact plus reasons to quarantine. The LLM classifier runs in addition to it and can only make a decision stricter.

## Inputs

- **Body**: the JMAP `textBody` parts, with HTML converted to text (`normalize.py`). Only this text is ever classified or published; an email's other representation (e.g. the HTML alternative of a plain-text email) is never exposed.
- **Hidden HTML** is dropped during conversion. `display:none`, `opacity:0`, `mso-hide:all`, the `hidden` attribute and zero-size `overflow:hidden` boxes remove an element and everything inside it. `font-size:0` and `visibility:hidden` are inherited and can be overridden by a descendant, as in CSS; email templates routinely set `font-size:0` on layout cells whose children set their own size.
- **Normalisation**: NFKC plus removal of Unicode format characters (zero-width joiners, bidi controls), so `1​2​3​4` and full-width digits match the same patterns as plain ASCII.
- **Automated sender** (`senders.py`): bulk or auto-generated headers (`List-Unsubscribe`, `Auto-Submitted`, `Precedence`, ESP headers) or a role address such as `noreply@`, `no_reply@`, `nepasrepondre@`.

## Redactions

| Finding | Rule |
|---|---|
| Codes | 4–10 digits, digit groups, or 4–10 character letter/digit mixes (optionally dash-grouped) within 80 characters of an authentication word in English, French or Russian. Postal-code phrases are not authentication words; `#1234`-style numbers are ignored. |
| Labelled codes | Any upper-case/digit value up to 40 characters directly after "code", "passcode", "PIN" or "код" (with optional `:`/"is"). Catches letter-only codes such as `NCKKWG`. |
| Passwords | The value following "password", "mot de passe", "пароль" and variants with `:`, `=`, "is", "est", "c'est", "это" or a dash. |
| Secrets | Known key formats (AWS, GitHub, GitLab, Slack, Stripe, Anthropic, OpenAI-style, Google, npm, JWTs, bearer tokens) and values labelled "api key", "token", "secret" and similar. |
| Links | Replaced by `[link removed: host]` when any of: the email is an automated authentication email; the URL has a sensitive parameter (`token`, `code`, `key`, `sig`, `session`, …); the sender is automated and the URL holds a token of 16+ characters; or the URL or body mentions authentication and the URL holds a token of 8+ characters. A token is a path, query or fragment component that mixes letters and digits, mixes upper and lower case, or is a long number. Unparseable URLs are removed. |

Links shared by people (documents, videos) are kept unless they look like authentication links, so that the agent keeps useful references.

## Quarantine

- Recovery or backup codes, wallet seed phrases and private keys anywhere in the email: these secrets do not expire.
- An authentication email (judged by its subject) in which no secret was located. Something was expected and not found, so the email is withheld rather than published on the assumption that the rules missed it.

## Decision

`QUARANTINE` if any quarantine reason applies, otherwise `REDACT` if any span was found, otherwise `SAFE`.
