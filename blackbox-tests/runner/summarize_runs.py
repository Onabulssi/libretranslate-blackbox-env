"""Summarize repeated random-order runs of the suite into one report.

Reads <reports>/runs.tsv (one line per run: run number, random-order seed, pytest exit code)
and each run's JUnit file <reports>/run-<n>.xml, then writes <reports>/summary.md and
<reports>/summary.json and prints the Markdown (for the GitHub job summary).

A test that passes in some runs and fails in others depends on the order it runs in, or is
flaky: its failing runs' seeds reproduce the order.

Usage: python summarize_runs.py <reports-dir> [--bucket global]
Standard library only, so it runs on the CI host without the suite's dependencies.
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


def read_runs(reports: Path) -> list[dict]:
    runs = []
    for line in (reports / "runs.tsv").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        run, seed, exit_code = line.split("\t")
        runs.append({"run": int(run), "seed": int(seed), "exit_code": int(exit_code)})
    return runs


def read_junit(path: Path) -> list[dict]:
    """Test cases in the order they ran, each with its outcome."""
    cases = []
    for case in ET.parse(path).getroot().iter("testcase"):
        outcome, message = "passed", ""
        for tag in ("failure", "error", "skipped"):
            element = case.find(tag)
            if element is not None:
                outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[tag]
                message = element.get("message", "")
                break
        cases.append({
            "id": f"{case.get('classname', '')}::{case.get('name', '')}",
            "outcome": outcome,
            "message": message,
            "time": float(case.get("time") or 0),
        })
    return cases


def summarize(reports: Path, bucket: str) -> tuple[dict, str]:
    runs = read_runs(reports)
    by_test: dict[str, dict[int, str]] = defaultdict(dict)
    messages: dict[tuple[str, int], str] = {}

    for run in runs:
        junit = reports / f"run-{run['run']}.xml"
        if not junit.exists():
            run["report"] = False
            continue
        run["report"] = True
        cases = read_junit(junit)
        run["order"] = [case["id"] for case in cases]
        run["counts"] = {o: sum(c["outcome"] == o for c in cases)
                         for o in ("passed", "failed", "error", "skipped")}
        run["time"] = round(sum(c["time"] for c in cases), 1)
        for case in cases:
            by_test[case["id"]][run["run"]] = case["outcome"]
            if case["outcome"] in ("failed", "error"):
                messages[(case["id"], run["run"])] = case["message"]

    unstable = []  # failed in at least one run
    for test_id, outcomes in sorted(by_test.items()):
        bad = sorted(r for r, o in outcomes.items() if o in ("failed", "error"))
        if bad:
            good = sorted(r for r, o in outcomes.items() if o == "passed")
            unstable.append({
                "id": test_id,
                "failed_runs": bad,
                "passed_runs": good,
                "kind": "order-dependent or flaky" if good else "fails every run",
                "first_message": messages[(test_id, bad[0])],
            })

    crashed = [r["run"] for r in runs if not r["report"] or r["exit_code"] not in (0, 1)]
    data = {"bucket": bucket, "runs": runs, "failing_tests": unstable, "runs_without_clean_exit": crashed}

    seeds = {r["run"]: r["seed"] for r in runs}
    lines = [
        f"# Random-order runs: {len(runs)} runs, bucket `{bucket}`",
        "",
        "| Run | Seed | Exit | Passed | Failed | Errors | Skipped | Time (s) |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in runs:
        if r["report"]:
            c = r["counts"]
            lines.append(f"| {r['run']} | {r['seed']} | {r['exit_code']} | {c['passed']} | "
                         f"{c['failed']} | {c['error']} | {c['skipped']} | {r['time']} |")
        else:
            lines.append(f"| {r['run']} | {r['seed']} | {r['exit_code']} | no report | | | | |")
    lines.append("")

    if unstable:
        lines += ["## Tests that failed", "",
                  "| Test | Failed in runs (seed) | Passed in | Kind | First failure |",
                  "|---|---|---|---|---|"]
        for t in unstable:
            failed = ", ".join(f"{r} ({seeds[r]})" for r in t["failed_runs"])
            passed = ", ".join(map(str, t["passed_runs"])) or "-"
            message = t["first_message"].replace("|", "\\|").replace("\n", " ")[:200]
            lines.append(f"| `{t['id']}` | {failed} | {passed} | {t['kind']} | {message} |")
        lines += ["", "Reproduce a run's order with the same seed:", "",
                  "```",
                  f"pytest --random-order-bucket={bucket} --random-order-seed=<seed>",
                  "```"]
    else:
        lines.append("Every test passed in every run.")
    if crashed:
        lines += ["", f"Runs that ended without a normal pytest result: {', '.join(map(str, crashed))}"]

    return data, "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("reports", type=Path)
    parser.add_argument("--bucket", default="global")
    args = parser.parse_args()

    data, markdown = summarize(args.reports, args.bucket)
    (args.reports / "summary.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    (args.reports / "summary.md").write_text(markdown, encoding="utf-8")
    sys.stdout.write(markdown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
