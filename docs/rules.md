# Deterministic rules

The rules layer (`src/email_gateway/rules.py`) inspects an email's normalised subject and body and returns spans to redact plus reasons to quarantine. The LLM classifier runs in addition to it and can only make a decision stricter.

## Inputs

- **Body**: the JMAP `textBody` parts, with HTML converted to text (`normalize.py`). Only this text is ever classified or published; an email's other representation (e.g. the HTML alternative of a plain-text email) is never exposed.
- **Hidden HTML** is dropped during conversion. `display:none`, `opacity:0`, `mso-hide:all`, the `hidden` attribute and zero-size `overflow:hidden` boxes remove an element and everything inside it. `font-size:0` and `visibility:hidden` are inherited and can be overridden by a descendant, as in CSS; email templates routinely set `font-size:0` on layout cells whose children set their own size.
- **Normalisation**: NFKC plus removal of Unicode format characters (zero-width joiners, bidi controls), so `1​2​3​4` and full-width digits match the same patterns as plain ASCII.
- **Look-alike letters** (`confusables.py`): patterns run on a copy of the text in which every word mixing Latin and Cyrillic letters is rewritten in its majority script (`Парoль` with a Latin `o` matches `пароль`). The rewrite is one character for one, so the spans found apply unchanged to the original text.
- **Automated sender** (`senders.py`): bulk or auto-generated headers (`List-Unsubscribe`, `Auto-Submitted`, `Precedence`, ESP headers) or a role address such as `noreply@`, `no_reply@`, `nepasrepondre@`.

## Redactions

| Finding | Rule |
|---|---|
| Codes | Searched in the text outside links (links are judged by the link rule, and copies of found codes are removed from them). Within 80 characters of an authentication word in English, French or Russian: 4–10 digits or digit groups (which may touch adjacent letters, since HTML conversion can glue a code to the next sentence); 4–10 character upper-case Latin or Cyrillic letter/digit mixes, optionally dash-grouped; or 4–12 character words of any case with at least three digits (`м41р3385`). Postal-code phrases are not authentication words; `#1234`-style numbers are ignored. Codes within 40 characters of an order, parcel, tracking, pickup, delivery, booking, appointment, invoice or ticket word (English, French, Russian) are kept, unless a verification, one-time, password or sign-in word is within 80 characters, so the agent can follow orders and deliveries. The same applies to labelled codes. |
| Labelled codes | A value up to 40 characters after "code", "passcode", "PIN" or "код" (directly, after `:`/"is", or after up to two words and a colon) that is upper-case or contains a digit. Catches letter-only codes such as `NCKKWG` and `код участника: k27-3-48120`. |
| Passwords | The whole token following "password", "mot de passe", "пароль" and variants with `:`, `=`, "is", "est", "c'est", "это" or a dash, optionally in quotes or guillemets. A token ending in a colon is a label, not a password. |
| Secrets | Known key formats (AWS, GitHub, GitLab, Slack, Stripe, Anthropic, OpenAI-style, Google, npm, JWTs, bearer tokens) and values labelled "api key", "token", "secret" and similar. |
| Links | Replaced by `[link removed: host]` when any of: the email is an automated authentication email; the URL has a sensitive parameter (`token`, `code`, `key`, `sig`, `session`, …); the sender is automated and the URL holds a token of 16+ characters; or the URL or body mentions authentication and the URL holds a token of 8+ characters. A token is a path, query or fragment component that mixes letters and digits, mixes upper and lower case, or is a long number. Unparseable URLs are removed. Order links are kept so the agent can follow orders, deliveries and bookings: in an email whose subject mentions an order, parcel, delivery, booking, appointment, invoice or ticket, or whose URL path does (when the email has no authentication wording), a link is removed only if the URL points at account access (login, sign-in, reset, password, magic link, one-time code, verification, activation, invitation, unlock, SSO, session) or sign-in, verification or activation wording appears within 80 characters before it. Authentication emails still lose their links. |

Links shared by people (documents, videos) are kept unless they look like authentication links, so that the agent keeps useful references.

Once a code, password or secret of four or more characters is found, every other copy of the same string in the subject and body is removed too, wherever it appears: inside links, glued to other text, or in a quoted reply.

## Quarantine

- Recovery codes (plural) or backup codes, wallet seed phrases and private keys anywhere in the email: these secrets do not expire.
- A single "recovery code" in mail from a person. From a service, a single "recovery code" is a one-time code and is redacted like one.
- An authentication email (judged by its subject; a subject about an order or parcel counts only if it also has a verification, one-time, password or sign-in word) in which no secret was located. Something was expected and not found, so the email is withheld rather than published on the assumption that the rules missed it.

## Decision

`QUARANTINE` if any quarantine reason applies, otherwise `REDACT` if any span was found, otherwise `SAFE`.
