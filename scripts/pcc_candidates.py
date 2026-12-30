#!/usr/bin/env python3
"""Search and check the record of performance ideas that were already tried.

    find WORDS...   candidates whose record contains every word, and older
                    source packets under docs/research/unapplied-candidates;
                    --path P keeps those that touch P, --status S one state
    check           validate every record, and that adopted commits landed

One JSON file per candidate lives in benchmarks/candidates. Its name is the
candidate's id, so parallel sessions add files and do not edit a shared one.
Every measured quantity is a cost: smaller is better.
"""
from __future__ import annotations

import argparse
from datetime import date
import json
import math
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
RECORDS = ROOT / "benchmarks" / "candidates"
PACKETS = ROOT / "docs" / "research" / "unapplied-candidates"
SCHEMA = "pcc.improvement_candidate.v1"
# What a record in each state has to say on top of the common fields.
STATES = {
    "open": {"next"},
    "adopted": set(),
    "rejected": {"reason", "reopen_when"},
}
COMMON = {"schema", "hypothesis", "issue", "paths", "commits", "status", "attempts"}
ATTEMPT = {"date", "base", "trial", "workload", "metric", "before", "after", "verdict", "evidence"}
# An ineligible measurement stays visible and can never support a decision.
VERDICTS = ("gain", "loss", "inconclusive", "ineligible")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _text(row, key):
    value = row[key]
    require(isinstance(value, str) and value.strip() == value and value, f"{key} must be a nonempty text")
    return value


def _commit(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value), f"not a full commit id: {value}")


def _attempt(row):
    require(isinstance(row, dict) and ATTEMPT <= row.keys() <= ATTEMPT | {"note"},
            f"an attempt needs {sorted(ATTEMPT)} and an optional note")
    date.fromisoformat(_text(row, "date"))
    _commit(row["base"])
    _commit(row["trial"])
    for key in ("workload", "metric", *(["note"] if "note" in row else [])):
        _text(row, key)
    require(_text(row, "evidence").startswith("https://") or (ROOT / row["evidence"]).exists(),
            f"evidence not found: {row['evidence']}")
    before, after = row["before"], row["after"]
    require(all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in (before, after)),
            "before and after must be positive costs")
    require(row["verdict"] in VERDICTS, f"unknown verdict {row['verdict']}")
    require(row["verdict"] != "gain" or after < before, "a gain has to lower the cost")
    require(row["verdict"] != "loss" or after > before, "a loss has to raise the cost")


def validate(record):
    """Raise ValueError unless the record supports the state it claims."""
    require(isinstance(record, dict) and record.get("schema") == SCHEMA, "unknown record schema")
    state = record.get("status")
    require(state in STATES, f"unknown status {state}")
    expected = COMMON | STATES[state]
    if "mechanism" in record or state == "open":
        expected = expected | {"mechanism"}
    require(record.keys() == expected, f"{state} needs exactly {sorted(expected)}")
    if "mechanism" in record:
        mechanism = record["mechanism"]
        require(isinstance(mechanism, dict) and set(mechanism) == {"metric", "direction", "probe"},
                "a mechanism needs a metric, a direction and a probe")
        _text(mechanism, "metric")
        _text(mechanism, "probe")
        require(mechanism["direction"] in ("decrease", "increase"), "invalid mechanism direction")
    for key in ("hypothesis", *sorted(STATES[state])):
        _text(record, key)
    require(type(record["issue"]) is int and record["issue"] > 0, "issue must be a number")
    for key in ("paths", "commits", "attempts"):
        require(isinstance(record[key], list), f"{key} must be a list")
    require(record["paths"] and all(isinstance(p, str) and p and not p.startswith("/") for p in record["paths"]),
            "name the repository paths that the idea changes")
    for commit in record["commits"]:
        _commit(commit)
    for row in record["attempts"]:
        _attempt(row)
    if state == "adopted":
        require(record["commits"] and any(row["verdict"] == "gain" for row in record["attempts"]),
                "adoption needs a commit and an eligible measured gain")
    return record


def load(directory=RECORDS):
    records = {}
    for path in sorted(directory.glob("*.json")):
        require(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", path.stem), f"{path.name}: use a kebab-case id")
        try:
            records[path.stem] = validate(json.loads(path.read_bytes()))
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{path.name}: {error}") from error
    return records


def find(records, words, *, path=None, status=None):
    """Every word has to occur. A path also matches the directory that contains it."""
    for name, record in records.items():
        text = (name + " " + json.dumps(record, ensure_ascii=False)).lower()
        if (all(word.lower() in text for word in words)
                and (status is None or record["status"] == status)
                and (path is None or any(p == path or p.startswith(path.rstrip("/") + "/")
                                         for p in record["paths"]))):
            yield name, record


def packets(words, directory=PACKETS):
    """Older ideas kept as source packets, named by their directory."""
    for folder in sorted(p for p in directory.glob("*") if p.is_dir()):
        text = folder.name + " " + " ".join(p.read_text(encoding="utf-8") for p in sorted(folder.rglob("*.md")))
        if all(word.lower() in text.lower() for word in words):
            yield folder


def describe(name, record):
    lines = [f"{name} [{record['status']}] #{record['issue']}", "  " + record["hypothesis"]]
    if "mechanism" in record:
        m = record["mechanism"]
        lines.append(f"  {m['direction']} {m['metric']} on {m['probe']}")
    for row in record["attempts"]:
        change = 100 * (row["after"] / row["before"] - 1)
        lines.append(f"  {row['date']} {row['workload']}: {row['metric']} {row['before']:g} -> {row['after']:g} "
                     f"({change:+.2f}%) {row['verdict']}")
    if not record["attempts"]:
        lines.append("  no recorded numbers")
    lines.extend(f"  {key.replace('_', ' ')}: {record[key]}" for key in ("reason", "reopen_when", "next")
                 if key in record)
    return "\n".join(lines)


def check_landed(records, revision="HEAD"):
    """An adopted commit has to be part of the history being checked."""
    for name, record in records.items():
        for commit in record["commits"] if record["status"] == "adopted" else ():
            run = subprocess.run(["git", "merge-base", "--is-ancestor", commit, revision], cwd=ROOT,
                                 capture_output=True, text=True, timeout=60)
            require(run.returncode == 0, f"{name}: adopted commit {commit} is not part of {revision}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    search = commands.add_parser("find")
    search.add_argument("words", nargs="*")
    search.add_argument("--path")
    search.add_argument("--status", choices=STATES)
    commands.add_parser("check")
    args = parser.parse_args(argv)
    try:
        records = load()
        if args.command == "check":
            check_landed(records)
            counts = ", ".join(f"{sum(r['status'] == s for r in records.values())} {s}" for s in STATES)
            print(f"{len(records)} candidates: {counts}")
            return 0
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    found = [describe(*item) for item in find(records, args.words, path=args.path, status=args.status)]
    if args.words and not args.path and not args.status:
        found.extend(f"{folder.relative_to(ROOT)} [source packet]" for folder in packets(args.words))
    print("\n\n".join(found) if found else "no matching candidate")
    return 0


if __name__ == "__main__":
    sys.exit(main())
