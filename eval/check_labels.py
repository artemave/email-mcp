"""Validate labels against the emails they describe.

Usage: python eval/check_labels.py EMAILS_JSONL LABELS_JSONL
Exits non-zero and lists every problem if any label is invalid or any email is unlabelled.
"""

import json
import sys

KINDS = {"code", "password", "link", "key", "other"}
FIELDS = {"id", "secrets", "withhold", "uncertain", "note"}


def problems(emails: dict[str, dict], labels: list[dict]) -> list[str]:
    found = []
    seen = set()
    for label in labels:
        id_ = label.get("id")
        if id_ not in emails:
            found.append(f"{id_}: not in the email file")
            continue
        if id_ in seen:
            found.append(f"{id_}: labelled more than once")
        seen.add(id_)
        if set(label) != FIELDS:
            found.append(f"{id_}: fields must be exactly {sorted(FIELDS)}, got {sorted(label)}")
            continue
        text = emails[id_]["subject"] + "\n" + emails[id_]["body"]
        for secret in label["secrets"]:
            if secret.get("kind") not in KINDS:
                found.append(f"{id_}: unknown kind {secret.get('kind')!r}")
            if not secret.get("text") or secret["text"] not in text:
                found.append(f"{id_}: secret {secret.get('text')!r} is not an exact substring")
    found += [f"{id_}: no label" for id_ in emails.keys() - seen]
    return found


def main(emails_path: str, labels_path: str) -> None:
    emails = {e["id"]: e for e in map(json.loads, open(emails_path))}
    labels = [json.loads(line) for line in open(labels_path) if line.strip()]
    found = problems(emails, labels)
    print("\n".join(found) or f"OK: {len(labels)} labels")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main(*sys.argv[1:])
