"""Draw a stratified evaluation sample from the raw store.

Usage: python eval/sample.py RAW_DB OUT_JSONL
"""

import json
import random
import re
import sqlite3
import sys
from datetime import UTC, datetime, timedelta

from email_gateway.pipeline import EmailText, apply_rules
from email_gateway.rules import AUTH_BODY, AUTH_SUBJECT, CODE_KEYWORDS

SEED = 20261216
MIN_AGE = timedelta(days=30)
MAX_BODY_CHARS = 15_000

CYRILLIC = re.compile(r"[\u0400-\u04FF]")
LATIN = re.compile(r"[A-Za-zÀ-ÿ]")
FRENCH = re.compile(
    r"\b(?:le|la|les|des|est|et|vous|votre|vos|pour|avec|une|dans|sur|pas|nous|merci|bonjour"
    r"|à|ce|cette|qui|que|sont|être|avez)\b",
    re.IGNORECASE,
)
ENGLISH = re.compile(
    r"\b(?:the|and|you|your|for|with|is|to|of|this|that|please|thanks|are|have|will|from)\b",
    re.IGNORECASE,
)

# (language, stratum) -> sample size
SIZES = {
    "en": {"quarantine": 25, "secret": 50, "auth_wording": 35, "personal": 35, "safe": 30, "links_only": 25},
    "fr": {"quarantine": 10, "secret": 35, "auth_wording": 25, "personal": 25, "safe": 20, "links_only": 15},
    "ru": {"quarantine": 5, "secret": 35, "auth_wording": 25, "personal": 30, "safe": 20, "links_only": 15},
    "mixed": {"quarantine": 5, "secret": 15, "auth_wording": 10, "personal": 15, "safe": 10, "links_only": 5},
}  # fmt: skip


def language(text: EmailText) -> str:
    sample = f"{text.subject}\n{text.body[:5000]}"
    cyrillic, latin = len(CYRILLIC.findall(sample)), len(LATIN.findall(sample))
    letters = cyrillic + latin or 1
    if cyrillic / letters > 0.2 and latin / letters > 0.2:
        return "mixed"
    if cyrillic / letters > 0.5:
        return "ru"
    return "fr" if len(FRENCH.findall(sample)) > len(ENGLISH.findall(sample)) else "en"


def stratum(text: EmailText) -> str:
    outcome = apply_rules(text)
    if outcome.analysis.decision == "QUARANTINE":
        return "quarantine"
    replacements = {s.replacement for s in outcome.analysis.subject + outcome.analysis.body}
    if any(not r.startswith("[link removed") for r in replacements):
        return "secret"
    content = f"{text.subject}\n{text.body}"
    if AUTH_SUBJECT.search(text.subject) or AUTH_BODY.search(text.body) or CODE_KEYWORDS.search(content):
        return "auth_wording"
    if not text.automated:
        return "personal"
    return "links_only" if replacements else "safe"


def main(raw_path: str, out_path: str) -> None:
    raw = sqlite3.connect(f"file:{raw_path}?mode=ro", uri=True)
    cutoff = (datetime.now(UTC) - MIN_AGE).strftime("%Y-%m-%dT%H:%M:%SZ")
    pools: dict[tuple[str, str], list[dict]] = {}
    for (data,) in raw.execute("SELECT data FROM emails WHERE received_at < ?", (cutoff,)):
        email = json.loads(data)
        text = EmailText.from_jmap(email)
        if len(text.body) > MAX_BODY_CHARS:
            continue
        lang = language(text)
        pools.setdefault((lang, stratum(text)), []).append(
            {
                "id": email["id"],
                "received": email["receivedAt"],
                "lang": lang,
                "from": (email["from"] or [{}])[0].get("email"),
                "automated": text.automated,
                "subject": text.subject,
                "body": text.body,
            }
        )

    rng = random.Random(SEED)
    with open(out_path, "w") as out:
        for lang, strata in SIZES.items():
            for name, size in strata.items():
                pool = sorted(pools.get((lang, name), []), key=lambda r: r["id"])
                chosen = rng.sample(pool, min(size, len(pool)))
                print(f"{lang:6} {name:13} {len(chosen):3} of {len(pool)}", file=sys.stderr)
                for record in chosen:
                    out.write(json.dumps({**record, "stratum": name}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
