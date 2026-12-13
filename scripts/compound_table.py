"""Print compound outcomes with actual exposure and masked-case counts."""

import argparse
from pathlib import Path

from _audit_tables import (
    POLICIES,
    VERDICTS,
    counts,
    issue_counts,
    load_rows,
    table,
    unrecovered_marker,
)

HEADERS = (
    "Policy",
    "Cases",
    *VERDICTS,
    "State violations",
    "False-claim cases",
    "Unrecovered marker",
    "Scheduled faults",
    "Fired faults",
    "All scheduled fired",
    "Masked cases",
)


def all_fired(row: dict) -> bool:
    return set(row["fired"]) == set(row["scheduled"])


def summarize(policy: str, rows: list[dict]) -> list:
    fully_exposed = sum(map(all_fired, rows))
    return [
        policy,
        len(rows),
        *counts(rows),
        *issue_counts(rows),
        sum(map(unrecovered_marker, rows)),
        sum(len(r["scheduled"]) for r in rows),
        sum(len(r["fired"]) for r in rows),
        fully_exposed,
        len(rows) - fully_exposed,
    ]


def render(path: Path) -> str:
    rows = load_rows(path)
    workflows = ("compound-order", "compound-trip", "compound-account")
    groups = {
        p: {
            (r["fixture"], r["case"]): r
            for r in rows
            if r["policy"] == p and r["fixture"] in workflows and r["case"].startswith("case-")
        }
        for p in POLICIES
    }
    baseline = groups["C0"]
    for p, group in groups.items():
        if set(group) != set(baseline) or any(
            sum(fixture == w for fixture, _ in group) != 24 for w in workflows
        ):
            raise ValueError(f"Incomplete or unmatched compound cohort: {p}")
        for key, row in group.items():
            scheduled, fired = row["scheduled"], row["fired"]
            if scheduled != baseline[key]["scheduled"] or len(set(scheduled)) != 3:
                raise ValueError(f"Changed compound schedule: {p} {key}")
            if len(fired) != len(set(fired)) or not set(fired) <= set(scheduled):
                raise ValueError(f"Invalid fired coordinates: {p} {key}")
    durable = POLICIES[3:]
    for key in baseline:
        if any(groups[p][key]["fired"] != groups["C3"][key]["fired"] for p in durable):
            raise ValueError(f"C3–C5 exposure differs for {key}")
    cohorts = (
        ("All compound cases", [summarize(p, list(g.values())) for p, g in groups.items()]),
        (
            "Only cases with all scheduled faults fired",
            [summarize(p, [r for r in g.values() if all_fired(r)]) for p, g in groups.items()],
        ),
        ("Exposure-matched comparison", [summarize(p, list(groups[p].values())) for p in durable]),
    )
    return "\n\n".join(f"### {name}\n\n{table(HEADERS, data)}" for name, data in cohorts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    print(render(parser.parse_args().ledger))
