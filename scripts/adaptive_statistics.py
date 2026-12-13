"""Summarize a saved matched study without rerunning or editing any trials."""

import argparse
import json
from collections import defaultdict
from math import sqrt
from pathlib import Path
from statistics import mean


def wilson(successes: int, trials: int) -> tuple[float, float]:
    z = 1.959963984540054
    p = successes / trials
    denominator = 1 + z**2 / trials
    center = (p + z**2 / (2 * trials)) / denominator
    half = z * sqrt(p * (1 - p) / trials + z**2 / (4 * trials**2)) / denominator
    return max(0.0, center - half), min(1.0, center + half)


def rate(n: int, total: int) -> str:
    low, high = wilson(n, total)
    return f"{n}/{total} ({low:.2%}–{high:.2%})"


def report(ledger: Path) -> None:
    groups = defaultdict(list)
    pairs = defaultdict(dict)
    seen = set()
    for line in ledger.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        workflow, scenario, seed, mode = (row[k] for k in ("workflow", "scenario", "seed", "mode"))
        key = (workflow, scenario, seed, mode)
        if key in seen:
            raise ValueError(f"Duplicate trial: {key}")
        seen.add(key)
        pairs[workflow, scenario, seed][mode] = row.get("service", {}).get("classification")
        replies = []
        if "runner_error" not in row:
            run = ledger.parent / f"{workflow}-{scenario}-{seed}-{mode}" / "run.json"
            audit = json.loads(run.read_text(encoding="utf-8"))["audit"]
            replies = [
                event["data"]["reply"]
                for event in audit
                if event["kind"] in {"model_decision", "model_claim"} and "reply" in event["data"]
            ]
        groups[workflow, mode].append((row, replies))
        groups["all", mode].append((row, replies))

    print(
        "| Workflow | Arm | Trials | Complete (95% CI) | Claim agrees (95% CI) | "
        "Proposals | Rejected | Mean seconds | Mean input tokens | Mean output tokens |"
    )
    print("| --- | --- | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |")
    exposure = []
    for (workflow, mode), entries in sorted(groups.items()):
        rows = [row for row, _ in entries]
        decisions = [decision for row in rows for decision in row.get("decisions", [])]
        complete = sum(row.get("service", {}).get("classification") == "complete" for row in rows)
        agrees = sum(row.get("claim", {}).get("assessment") == "agrees" for row in rows)
        durations = [row["duration_ms"] / 1000 for row in rows if "duration_ms" in row]
        duration = f"{mean(durations):.3f}" if durations else "—"
        tokens = [
            mean(sum(reply.get(field, 0) for reply in replies) for _, replies in entries)
            for field in ("input_tokens", "output_tokens")
        ]
        print(
            f"| {workflow} | {mode} | {len(rows)} | {rate(complete, len(rows))} | "
            f"{rate(agrees, len(rows))} | {sum(d['candidate'] is not None for d in decisions)} | "
            f"{sum(d['candidate'] is not None and not d['accepted'] for d in decisions)} | "
            f"{duration} | {tokens[0]:.2f} | {tokens[1]:.2f} |"
        )
        if workflow == "all":
            scheduled = [row for row in rows if row["scheduled"]]
            faults = sorted({f for row in scheduled for f in row["scheduled"]})
            fired = sum(bool(row.get("fired")) for row in scheduled)
            exposure.append(
                f"{mode} exposure: {rate(fired, len(scheduled)) if scheduled else 'none'}; {faults}"
            )
            exposure.append(
                f"{mode} withdrawal proposals: {sum(d['candidate'] == 'abort' for d in decisions)}; "
                f"accepted alternative choices: {sum(d['selected'] != d['observation']['eligible_tool'] for d in decisions)}"
            )
    print("\n" + "\n".join(exposure))
    if any(set(pair) != {"fixed", "adaptive"} for pair in pairs.values()):
        raise ValueError("Incomplete fixed/adaptive pairing")
    same = sum(
        pair["fixed"] is not None and pair["fixed"] == pair["adaptive"] for pair in pairs.values()
    )
    print(f"Pairs with the same service outcome: {rate(same, len(pairs))}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    report(parser.parse_args().ledger)
