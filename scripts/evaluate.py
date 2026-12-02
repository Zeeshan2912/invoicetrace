import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from traceap import extract, ollama

from .fixtures import ROOT


def run(provider):
    counts = defaultdict(Counter)
    mistakes = []
    for label in json.loads((ROOT / "labels.json").read_text()):
        pages = extract.pages((ROOT / label["file"]).read_bytes())
        invoice = (extract.extract if provider == "deterministic" else ollama.extract)(
            pages
        )
        method = pages[0].method
        for field, expected in label["fields"].items():
            v = getattr(invoice, field)
            actual = v.normalized if v.status == "found" else v.status
            category = (
                "wrong"
                if actual != expected
                else "correct_" + expected
                if expected in ("missing", "ambiguous")
                else "correct_value"
            )
            for group in (
                "all",
                "field/" + field,
                "method/" + method,
                "method/" + method + "/" + field,
                "split/" + label["split"],
            ):
                counts[group][category] += 1
            if actual != expected:
                mistakes.append(
                    {
                        "file": label["file"],
                        "field": field,
                        "expected": expected,
                        "actual": actual,
                    }
                )
    report = {
        "provider": provider,
        "documents": len(json.loads((ROOT / "labels.json").read_text())),
        "groups": {
            k: {
                **{
                    i: v[i]
                    for i in [
                        "correct_value",
                        "correct_missing",
                        "correct_ambiguous",
                        "wrong",
                    ]
                },
                "total": v.total(),
                "accuracy": 1 - v["wrong"] / v.total(),
            }
            for k, v in sorted(counts.items())
        },
        "errors": mistakes,
    }
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--provider", choices=["deterministic", "ollama"], default="deterministic"
    )
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    report = json.dumps(run(args.provider), indent=2)
    if args.out:
        args.out.parent.mkdir(exist_ok=True, parents=True)
        args.out.write_text(report)
    print(report)
