"""Run the rules and a local model over an evaluation set and save each outcome.

Usage: python eval/run_llm.py MODEL_GGUF OUT_JSONL EMAILS_JSONL [LABELS_JSONL...]
                              [--gpu] [--threads N] [--limit N]

The model runs in llama-server ($LLAMA_SERVER, default `llama-server` on PATH), on the CPU
unless --gpu is given.

The output holds published email text, so keep it under data/. Interrupted runs resume. Score
the result with eval/score.py ... --run OUT_JSONL.
"""

import json
import os
import sys
import time
from pathlib import Path

from score import load, outcome_record

from email_gateway import llama_server
from email_gateway.classifier import Classifier
from email_gateway.pipeline import EmailText, apply_classifier, apply_rules


def main(args: list[str]) -> None:
    gpu = "--gpu" in args
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else None
    threads = int(args[args.index("--threads") + 1]) if "--threads" in args else None
    paths = [
        a
        for i, a in enumerate(args)
        if not a.startswith("--") and args[i - 1] not in ("--limit", "--threads")
    ]
    model_path, out_path, data_paths = paths[0], Path(paths[1]), paths[2:]

    pairs = load(data_paths)[:limit]
    done = {json.loads(line)["id"] for line in open(out_path)} if out_path.exists() else set()
    started = time.time()
    fd = os.open(out_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with llama_server.running(model_path, threads, gpu) as url, os.fdopen(fd, "a") as out:
        classifier = Classifier(url)
        for position, (email, _) in enumerate(pairs, 1):
            if email["id"] in done:
                continue
            t = time.time()
            text = EmailText(email["subject"], email["body"], email["automated"])
            outcome = apply_classifier(apply_rules(text), classifier)
            record = outcome_record(email, outcome)
            record["answers"] = outcome.review.answers if outcome.review else []
            record["seconds"] = round(time.time() - t, 2)
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
            print(f"\r{position}/{len(pairs)} {time.time() - started:.0f}s", end="", file=sys.stderr)
    print(file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1:])
