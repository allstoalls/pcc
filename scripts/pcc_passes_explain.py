#!/usr/bin/env python3
"""Query observed pass groups and slot decisions without running the compiler."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def _validate(record):
    if not isinstance(record, dict) or "event" not in record:
        raise ValueError("expected telemetry event object")
    event = record["event"]
    if event == "pass":
        fields = ("module", "pass", "status")
    elif event == "pipeline":
        fields = ("module", "status")
        names = record.get("passes")
        if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
            raise ValueError("pipeline needs pass names")
    elif event == "decision":
        if record.get("schema") != "pcc.optimization_decision.v1":
            raise ValueError("unsupported decision schema")
        fields = ("module", "pass", "phase", "function", "decision", "category", "reason")
        if "candidate" not in record or not isinstance(record["candidate"], (str, type(None))):
            raise ValueError("decision needs a slot name or null for a function")
    else:
        return
    if not all(isinstance(record.get(key), str) for key in fields):
        raise ValueError(f"{event} needs string fields {', '.join(fields)}")


def _format(record):
    if record["event"] == "decision":
        slot = f" %{record['candidate']}" if record["candidate"] is not None else ""
        facts = " ".join(f"{key}={record[key]}" for key in (
            "accesses", "estimated_phi_operands", "budget", "block", "opcode", "callee"
        ) if key in record)
        return (f"{record['module']} @{record['function']}{slot} "
                f"{record['pass']}/{record['phase']} {record['decision']} "
                f"{record['category']} {record['reason']} {facts}").rstrip()
    name = record["pass"] if record["event"] == "pass" else "+".join(record["passes"])
    elapsed = record.get("elapsed_ms")
    if elapsed is None and isinstance(record.get("seconds"), (int, float)):
        elapsed = round(record["seconds"] * 1000, 3)
    line = f"{record['module']}: {name}: {record['status']}: {elapsed if elapsed is not None else 'unknown'} ms"
    steps = "; ".join(
        f"{step['pass']} {'changed' if step['changed'] else 'unchanged'}"
        for step in record.get("steps", ())
    )
    return f"{line} ({steps})" if steps else line


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--telemetry", type=Path, help="existing PCC_PYTHON_IR_PASS_TELEMETRY_PATH JSONL")
    parser.add_argument("--module", help="exact module name")
    parser.add_argument("--function", help="only decisions for this IR function (without @)")
    parser.add_argument("--candidate", help="only decisions for this slot (without %%)")
    ns = parser.parse_args(argv)
    filters = {key: value for key, value in (
        ("module", ns.module), ("function", ns.function), ("candidate", ns.candidate)
    ) if value is not None}
    events = []
    identity = None
    if ns.telemetry:
        digest = hashlib.sha256()
        with ns.telemetry.open("rb") as stream:
            for number, line in enumerate(stream, 1):
                digest.update(line)
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                    _validate(record)
                    if record["event"] in ("pass", "pipeline", "decision") and all(
                        record.get(key) == value for key, value in filters.items()
                    ):
                        events.append(record)
                except ValueError as exc:
                    parser.error(f"{ns.telemetry}:{number}: {exc}")
        identity = {"path": str(ns.telemetry.resolve()), "sha256": digest.hexdigest()}
    # A pipeline without steps cannot establish which individual passes ran.
    records = [r for r in events if r["event"] == "pass"]
    data = {
        "schema": "pcc.diagnostics.pass_explain.v1",
        "status": "OBSERVED" if events else "UNKNOWN",
        "source": identity,
        "passes": records,
        "pipelines": [r for r in events if r["event"] == "pipeline"],
        "decisions": [r for r in events if r["event"] == "decision"],
        "ran": [r["pass"] for r in records if r["status"] == "run"],
        "skipped": [r["pass"] for r in records if r["status"].startswith("skip")],
        "limitation": "Decisions cover the recorded phase only. Later passes can change its output.",
    }
    if ns.format == "json":
        print(json.dumps(data, indent=2, sort_keys=True))
    elif events:
        for event in events:
            print(_format(event))
    else:
        print("UNKNOWN: no matching pass events or decisions. Defaults do not prove passes ran.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
