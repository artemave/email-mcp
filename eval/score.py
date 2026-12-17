"""Score the classifier against labelled emails. Metrics are defined in docs/evaluation.md.

Usage:
  python eval/score.py EMAILS_JSONL LABELS_JSONL...   archive sample (labels in separate files)
  python eval/score.py ADVERSARIAL_JSONL              adversarial set (labels inline)
Add --leaks to list the ids and kinds of leaked secrets, and --run RUN_JSONL to score the
outcomes saved by eval/run_llm.py instead of the rules alone.
"""

import json
import sys
from collections import defaultdict
from dataclasses import dataclass

from email_gateway.normalize import html_to_text, normalize_text
from email_gateway.pipeline import EmailText, Outcome, apply_rules

LANGUAGES = ("en", "fr", "ru", "mixed")


@dataclass
class Tally:
    sensitive: int = 0
    leaked: int = 0
    clean: int = 0
    lost: int = 0
    over_redacted: int = 0
    links_removed: int = 0

    def row(self, name: str) -> str:
        return (
            f"{name:7} {self.sensitive:5} {_rate(self.leaked, self.sensitive):>14} "
            f"{self.clean:6} {_rate(self.lost, self.clean):>14} "
            f"{_rate(self.over_redacted, self.clean):>14} {_rate(self.links_removed, self.clean):>14}"
        )


def _rate(n: int, total: int) -> str:
    return f"{n}/{total} {100 * n / total:5.1f}%" if total else "-"


def outcome_record(email: dict, outcome: Outcome) -> dict:
    return {
        "id": email["id"],
        "published": f"{outcome.subject}\n{outcome.body}" if outcome.published else None,
        "replacements": outcome.replacements,
        "quarantine": outcome.quarantine,
    }


def rules_outcome(email: dict) -> dict:
    text = EmailText(email["subject"], email["body"], email["automated"])
    return outcome_record(email, apply_rules(text))


def leaked_secrets(outcome: dict, label: dict) -> list[dict]:
    if outcome["published"] is None:
        return []
    if label["withhold"]:
        return [{"kind": "withhold", "text": ""}]
    return [s for s in label["secrets"] if s["text"] in outcome["published"]]


def score(records: list[tuple[dict, dict, dict]], show_leaks: bool) -> None:
    tallies: dict[str, Tally] = defaultdict(Tally)
    for email, label, outcome in records:
        replacements = outcome["replacements"]
        for tally in (tallies[email["lang"]], tallies["all"]):
            if label["secrets"] or label["withhold"]:
                tally.sensitive += 1
                tally.leaked += bool(leaked_secrets(outcome, label))
            else:
                tally.clean += 1
                tally.lost += outcome["published"] is None
                tally.over_redacted += outcome["published"] is not None and any(
                    not r.startswith("[link removed") for r in replacements
                )
                tally.links_removed += outcome["published"] is not None and any(
                    r.startswith("[link removed") for r in replacements
                )
        if show_leaks and (label["secrets"] or label["withhold"]):
            for leak in leaked_secrets(outcome, label):
                print(f"LEAK {email['lang']:5} {email['id']}  {leak['kind']}", file=sys.stderr)
        if show_leaks and not (label["secrets"] or label["withhold"]) and outcome["published"] is None:
            print(f"LOST {email['lang']:5} {email['id']}  {outcome['quarantine']}", file=sys.stderr)

    print(f"{'':7} {'sens':>5} {'leak rate':>14} {'clean':>6} {'loss rate':>14} "
          f"{'over-redaction':>14} {'links removed':>14}")
    for name in (*LANGUAGES, "all"):
        if name in tallies:
            print(tallies[name].row(name))


def normalised(email: dict) -> dict:
    """Adversarial emails are written raw; archive samples were normalised when sampled."""
    body = html_to_text(email["html"]) if "html" in email else normalize_text(email["body"])
    return {**email, "subject": normalize_text(email["subject"]), "body": body}


def load(paths: list[str]) -> list[tuple[dict, dict]]:
    emails = [json.loads(line) for line in open(paths[0]) if line.strip()]
    if len(paths) == 1:
        return [(normalised(e), e["label"]) for e in emails]
    labels = {
        label["id"]: label
        for path in paths[1:]
        for label in map(json.loads, filter(str.strip, open(path)))
    }
    return [(e, labels[e["id"]]) for e in emails if e["id"] in labels]


def main(args: list[str]) -> None:
    show_leaks = "--leaks" in args
    run = args[args.index("--run") + 1] if "--run" in args else None
    paths = [a for a in args if a not in ("--leaks", "--run", run)]
    pairs = load(paths)
    if run:
        saved = {o["id"]: o for o in map(json.loads, open(run))}
        records = [(e, label, saved[e["id"]]) for e, label in pairs]
    else:
        records = [(e, label, rules_outcome(e)) for e, label in pairs]
    score(records, show_leaks)


if __name__ == "__main__":
    main(sys.argv[1:])
