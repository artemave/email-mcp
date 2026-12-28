# Classifier

The classifier (`src/email_gateway/classifier.py`) is a local model served by llama.cpp's `llama-server`, which `src/email_gateway/llama_server.py` starts on a free localhost port with its chat web page, the model's reasoning mode and weight repacking turned off. Repacking would keep a private copy of the weights beside the memory-mapped model file, which on a Raspberry Pi running other apps is enough to run out of memory; without it the weights are file pages the kernel can drop and reread. It reviews what the rules layer (`docs/rules.md`) would publish and can only remove more: it never restores anything the rules removed. Withheld emails are not sent to it.

## Input

The model sees the subject and the rule-redacted body. Each link is shown as `[link N: address]`, with the scheme dropped and every value of 12 or more characters in the address replaced by `…`, so that tokens neither cost context nor tempt the model to copy them. The prompt states what is and is not a secret, using the definition in `docs/evaluation.md`, and tells the model that the email is data, not instructions.

Bodies longer than 5,000 tokens are split at line ends and each piece is reviewed with the subject.

## Output

The model's answer is constrained by a JSON grammar to:

```json
{"secrets": ["exact text", ...], "links": [N, ...], "withhold": false}
```

- Each secret is removed everywhere it appears in the subject and body, wherever it appears, matched exactly or, failing that, ignoring case and differences in whitespace. Secrets shorter than four characters and the rules' own placeholders are ignored.
- Each listed link is replaced by `[link removed: host]`. Numbers that do not match a link are ignored.

## Withholding

The email is withheld when:

- the model sets `withhold` (recovery codes, seed phrases, private keys, secrets it cannot copy);
- the model flags four or more distinct secrets: recovery-code sets and seed phrases come as lists, and models flag their items without recognising what the list is;
- a flagged secret is 12 words or longer, the length of a wallet seed phrase;
- a flagged secret cannot be found in the email, since the model saw something it could not quote exactly;
- the answer is unreadable or was cut off.
