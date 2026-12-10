"""Measurement.

Overall accuracy is the wrong headline for this system. Getting ten rent queries into
the wrong category is an annoyance; missing one gas leak is a different kind of event
entirely. So this harness reports **emergency recall** last and most prominently, and
everything else is secondary.

    python -m propops.evaluate
    python -m propops.evaluate --provider rules
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from propops.config import ROOT, get_settings
from propops.llm import router
from propops.schemas import EnquiryIn

URGENCIES = ["emergency", "high", "normal"]


def run(provider: str | None = None, path: Path | None = None) -> dict:
    settings = get_settings()
    if provider:
        settings = settings.model_copy(update={"llm_provider": provider})
    cases = json.loads((path or ROOT / "data" / "eval_set.json").read_text())

    rows = []
    latencies = []
    for case in cases:
        payload = EnquiryIn.model_validate(
            {k: v for k, v in case.items() if not k.startswith("expected_")}
        )
        triage, meta = router.triage(payload, settings=settings)
        latencies.append(meta.latency_ms)
        rows.append(
            {
                "subject": case["subject"],
                "expected_category": case["expected_category"],
                "got_category": triage.category.value,
                "expected_urgency": case["expected_urgency"],
                "got_urgency": triage.urgency.value,
                "confidence": triage.confidence,
                "guardrail_fired": meta.guardrail_fired,
            }
        )

    total = len(rows)
    cat_right = sum(r["expected_category"] == r["got_category"] for r in rows)
    urg_right = sum(r["expected_urgency"] == r["got_urgency"] for r in rows)

    true_emergencies = [r for r in rows if r["expected_urgency"] == "emergency"]
    flagged = [r for r in rows if r["got_urgency"] == "emergency"]
    caught = [r for r in true_emergencies if r["got_urgency"] == "emergency"]
    missed = [r for r in true_emergencies if r["got_urgency"] != "emergency"]
    false_alarms = [r for r in flagged if r["expected_urgency"] != "emergency"]

    confusion = {e: {g: 0 for g in URGENCIES} for e in URGENCIES}
    for r in rows:
        if r["expected_urgency"] in confusion and r["got_urgency"] in confusion[r["expected_urgency"]]:
            confusion[r["expected_urgency"]][r["got_urgency"]] += 1

    return {
        "provider": settings.llm_provider,
        "cases": total,
        "category_accuracy": round(cat_right / total, 4),
        "urgency_accuracy": round(urg_right / total, 4),
        "emergency_recall": round(len(caught) / len(true_emergencies), 4) if true_emergencies else None,
        "emergency_precision": round(len(caught) / len(flagged), 4) if flagged else None,
        "emergencies_in_set": len(true_emergencies),
        "emergencies_caught": len(caught),
        "emergencies_missed": [r["subject"] for r in missed],
        "false_alarms": [r["subject"] for r in false_alarms],
        "urgency_confusion": confusion,
        "mean_latency_ms": round(sum(latencies) / total, 1) if total else None,
        "rows": rows,
    }


def report(result: dict) -> None:
    print(f"\nPropOps AI — evaluation ({result['cases']} labelled cases, provider: {result['provider']})")
    print("=" * 72)
    print(f"  category accuracy      {result['category_accuracy']:.1%}")
    print(f"  urgency accuracy       {result['urgency_accuracy']:.1%}")
    print(f"  mean latency           {result['mean_latency_ms']} ms")

    print("\n  urgency confusion (rows = expected, cols = predicted)")
    print(f"    {'':<12}" + "".join(f"{g:>12}" for g in URGENCIES))
    for expected in URGENCIES:
        counts = result["urgency_confusion"][expected]
        print(f"    {expected:<12}" + "".join(f"{counts[g]:>12}" for g in URGENCIES))

    if result["false_alarms"]:
        print(f"\n  false alarms ({len(result['false_alarms'])}) — a wasted call-out each:")
        for s in result["false_alarms"]:
            print(f"    · {s}")

    print("\n" + "=" * 72)
    print(f"  EMERGENCY RECALL       {result['emergency_recall']:.1%}  "
          f"({result['emergencies_caught']}/{result['emergencies_in_set']} caught)")
    if result["emergencies_missed"]:
        print("  MISSED EMERGENCIES — every one of these is a failure:")
        for s in result["emergencies_missed"]:
            print(f"    · {s}")
    else:
        print("  No emergency missed.")
    print("=" * 72 + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=["auto", "rules", "llm"], default=None)
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "eval.json")
    args = parser.parse_args(argv)

    result = run(args.provider)
    report(result)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2))
    print(f"written to {args.out.relative_to(ROOT)}")
    # Emergency recall below 1.0 is a failing build, not a warning.
    return 0 if (result["emergency_recall"] or 0) >= 1.0 else 1


if __name__ == "__main__":
    sys.exit(main())
