"""Print exhaustive single-fault combined-verdict tables from the audit ledger."""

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
    verdict,
)

HEADERS = (
    "Workflow",
    "Policy",
    "Cases",
    *VERDICTS,
    "State violations",
    "False-claim cases",
    "Duplicate-effect cases",
    "Not cleanly resolved",
    "Unrecovered marker",
    "Legacy invariant violations",
)


def render(path: Path) -> str:
    rows = load_rows(path)
    fixtures = (
        ("Order main", "order", "exhaustive", "case-", POLICIES, 44),
        ("Order rollback", "order", "exhaustive", "rollback-", ("C4", "C5"), 22),
        ("Trip fixtures", "trip", "trip-exhaustive", "case-", ("C5",), 42),
        ("Trip rollback", "trip", "trip-exhaustive", "rollback-", ("C5",), 22),
        ("Account fixtures", "account", "account-exhaustive", "case-", ("C5",), 34),
        ("Account rollback", "account", "account-exhaustive", "rollback-", ("C5",), 15),
    )
    tables = {}
    for section, workflow, fixture, prefix, policies, expected in fixtures:
        output = []
        schedules = []
        for policy in policies:
            selected = [
                r
                for r in rows
                if r["fixture"] == fixture
                and r["policy"] == policy
                and r["case"].startswith(prefix)
                and not r["case"].endswith("control")
            ]
            if len(selected) != expected or any(len(r["scheduled"]) != 1 for r in selected):
                raise ValueError(f"Incomplete single-fault cohort: {section} {policy}")
            schedules.append({r["case"]: r["scheduled"] for r in selected})
            output.append(
                [
                    workflow if prefix == "case-" else f"{workflow} rollback",
                    policy,
                    len(selected),
                    *counts(selected),
                    *issue_counts(selected),
                    sum("duplicate_effect" in r["service"]["violations"] for r in selected),
                    sum(verdict(r) not in ("complete", "clean_abort") for r in selected),
                    sum(map(unrecovered_marker, selected)),
                    sum(r["legacy"]["classification"] == "invalid" for r in selected),
                ]
            )
        if any(schedule != schedules[0] for schedule in schedules):
            raise ValueError(f"Schedules are not matched: {section}")
        key = section.replace(" rollback", " fixtures") if workflow != "order" else section
        tables.setdefault(key, []).extend(output)
    return "\n\n".join(f"### {name}\n\n{table(HEADERS, data)}" for name, data in tables.items())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    print(render(parser.parse_args().ledger))
