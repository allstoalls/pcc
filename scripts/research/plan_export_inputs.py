"""Replay the two export-read proposals on a frozen v3 compiler input.

This objective counts the bytes of the metadata and module rows read by
singleton workers. It cannot select a faster compiler. Verify timing and
native artifacts separately on fixed inputs.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

from pcc.frontends.python import pipeline_exports as wire
from scripts import pcc_optimization_feedback as feedback
from scripts.pcc_optimization_opportunities import require
from scripts.pcc_optimization_trials import sha


def _omit(value):
    """Change only the absence tag of a complete argument descriptor."""
    count = 0
    if isinstance(value, dict):
        if (value.get("default") == {wire._EXPORT_DEFAULT_WIRE_KEY: "absent"}
                and {"name", "kind", "annotation", "has_default"} <= value.keys()):
            value["default"] = None
            count += 1
        value = value.values()
    for child in value:
        if isinstance(child, (list, dict)):
            count += _omit(child)
    return count


def _row(payload, known):
    original = json.loads(payload)
    count = _omit(original)
    refs = []

    def decode(data, names):
        if known is None:
            return wire._native_export_from_owned_wire(data)
        return wire._row_module_references(data, known, names)

    decoded = decode(json.loads(payload), refs)
    if not count:
        return decoded, refs, 0
    tag = json.dumps({wire._EXPORT_DEFAULT_WIRE_KEY: "absent"})
    require(json.dumps(original) == payload.replace('"default": ' + tag, '"default": null'),
            "expected canonical argument records")
    after = []
    require(decode(original, after) == decoded and refs == after, "changed exports or references")
    return decoded, refs, count


def _dependency_index(metadata, order):
    """Check all projected slices against the reader of the whole object."""
    raw = metadata["P"]
    table = wire._indexed_native_export_metadata(metadata, "P")
    require(list(table) == list(order), "dependency order differs")
    pieces = [json.dumps({k: table[k]})[1:-1].encode() for k in order]
    require(b"{" + b", ".join(pieces) + b"}" == raw.encode(), "noncanonical dependencies")
    starts = [3]
    for part in pieces:
        starts.append(starts[-1] + len(part) + 2)
    offset, length = metadata._places["P"]
    require(length == starts[-1], "dependency row changed")
    for i, name in enumerate(order):
        metadata._stream.seek(offset + starts[i])
        part = metadata._stream.read(starts[i + 1] - starts[i] - 2)
        require(json.loads(b"{" + part + b"}") == {name: list(table[name])}, "wrong dependency owner")
    extra = len(json.dumps({**metadata._places, "p": starts})) - len(json.dumps(metadata._places))
    return table, dict(dependency_row=length, additional_index=extra, dependency_reads=sum(map(len, pieces)))


def costs(path):
    with path.open("rb") as stream:
        header = (wire._NATIVE_EXPORT_INDEXED_SCHEMA + "\n").encode()
        require(stream.readline() == header, "expected v3 exports")
        placed = wire._placed_native_export_rows(stream)
        require(placed is not None, "missing v3 row locations")
        metadata, rows, order = placed
        require(order and "p" not in metadata, "need exports before dependency projection")
        table, counts = _dependency_index(metadata, order)
        known = set(order)
        classes = wire._indexed_native_export_metadata(metadata, "D")
        readers = known.intersection(wire._indexed_native_export_metadata(metadata, "C"))
        _, _, surface = _row(metadata["H"], None)
        edges, extra, absent = {}, {}, {}
        for name in order:
            decoded, edges[name], absent[name] = _row(wire._indexed_module_row_payload(rows[name]), known)
            extra[name] = [d[0] for d in wire.own_derived_classes(decoded, classes).values() if d[0] in known]
        # Only the root imports code. Other modules contribute references
        # from their exported types, bases and members.
        uses = Counter()
        for name in order:
            pending = [name, *table[name], *extra[name]]
            selected = set()
            while pending:
                current = pending.pop()
                if current not in selected:
                    selected.add(current)
                    pending.extend(edges[current])
            uses.update(selected)
        sizes = {name: rows._places[name][1] for name in order}
        host = metadata._places["H"][1]
        shared = path.stat().st_size - len(header) - sum(sizes.values()) - host
        total = shared * len(order) + host * len(readers) + sum(sizes[k] * uses[k] for k in order)
        counts = dict(absent_args=sum(uses[k] * absent[k] for k in order),
                      surface=surface * len(readers), **counts)
        return total, counts, len(order)


def plan(path, source, replay=None):
    digest = sha(path)
    total, counts, n = costs(path)
    require(sha(path) == digest, "exports changed during replay")
    tag = json.dumps({wire._EXPORT_DEFAULT_WIRE_KEY: "absent"})
    savings = {
        "project_dependencies": (counts["dependency_row"] - counts["additional_index"]) * n
                                - counts["dependency_reads"],
        "omit_absent_marker": (counts["absent_args"] + counts["surface"]) * (len(tag) - len("null")),
    }
    identity = dict(source=source, exports_sha256=digest,
                    objective="estimated cumulative JSON input bytes on singleton views",
                    code=feedback.sources(wire.__file__))

    def evaluate(policy):
        rules = {name: savings[name] for name in policy}
        return feedback.Trial(total - sum(rules.values()), dict(verified_rows=n, rules=rules))

    def propose(policy, evidence):
        return [policy + [key] for key in savings if key not in policy]

    report, _ = feedback.search(identity, [], evaluate, propose, rounds=4)
    report["counts"] = counts
    if replay is not None:
        feedback.check_replay(report, replay, "export plan")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exports", type=Path)
    parser.add_argument("--source", required=True, help="revision label of the retained input")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()
    prior = json.loads(args.replay.read_bytes()) if args.replay else None
    report = plan(args.exports, args.source, prior)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps(report["trials"][report["selected"]]))


if __name__ == "__main__":
    main()
