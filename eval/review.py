"""Review proposed labels in the terminal.

Usage: python eval/review.py EMAILS_JSONL LABELS_JSONL [--all]

Shows emails whose label has secrets or is uncertain (every email with --all) and is not yet
reviewed, with labelled secrets highlighted. Keys: a accept, n not sensitive, e edit the label
in $EDITOR, s skip, q quit. Decisions are saved immediately: LABELS_JSONL is rewritten and the id
is appended to LABELS_JSONL.reviewed.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HIGHLIGHT, RESET, DIM = "\033[1;37;41m", "\033[0m", "\033[2m"


def highlighted(text: str, secrets: list[dict]) -> str:
    for secret in sorted(secrets, key=lambda s: -len(s["text"])):
        text = text.replace(secret["text"], f"{HIGHLIGHT}{secret['text']}{RESET}")
    return text


def edit(label: dict) -> dict:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(label, f, ensure_ascii=False, indent=2)
    try:
        subprocess.run([os.environ.get("EDITOR", "vi"), f.name], check=True)
        return json.load(open(f.name))
    finally:
        os.unlink(f.name)


def save(path: Path, labels: dict[str, dict]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in labels.values()))
    tmp.replace(path)


def main(emails_path: str, labels_path: str, *flags: str) -> None:
    emails = {e["id"]: e for e in map(json.loads, open(emails_path))}
    path = Path(labels_path)
    labels = {l["id"]: l for l in map(json.loads, open(path))}
    reviewed_path = Path(f"{labels_path}.reviewed")
    reviewed = set(reviewed_path.read_text().split()) if reviewed_path.exists() else set()
    queue = [
        id_
        for id_, label in labels.items()
        if id_ not in reviewed and ("--all" in flags or label["secrets"] or label["uncertain"] or label["withhold"])
    ]

    for position, id_ in enumerate(queue, 1):
        email, label = emails[id_], labels[id_]
        print("\033[2J\033[H", end="")
        print(f"{DIM}[{position}/{len(queue)}] {id_} {email['lang']} {email['received'][:10]} "
              f"{email['from']} automated={email['automated']}{RESET}")
        print(f"Subject: {highlighted(email['subject'], label['secrets'])}\n")
        print(highlighted(email["body"], label["secrets"]))
        print(f"\n{DIM}{'─' * 80}{RESET}")
        for secret in label["secrets"]:
            print(f"  {secret['kind']:8} {secret['text']}")
        print(f"  withhold={label['withhold']} uncertain={label['uncertain']}  {label['note']}")
        while True:
            key = input("[a]ccept [n]ot sensitive [e]dit [s]kip [q]uit > ").strip().lower()
            if key == "q":
                return
            if key == "s":
                break
            if key in ("a", "n", "e"):
                if key == "n":
                    label = {**label, "secrets": [], "withhold": False}
                elif key == "e":
                    label = edit(label)
                labels[id_] = {**label, "uncertain": False}
                save(path, labels)
                with reviewed_path.open("a") as f:
                    f.write(id_ + "\n")
                break


if __name__ == "__main__":
    main(*sys.argv[1:])
