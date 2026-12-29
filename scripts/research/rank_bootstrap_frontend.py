"""Choose real compiler workers to replay from two ordinary self-build logs.

Rows name the code that was compiled. A separate stack profile of that
worker identifies which compiler functions spent CPU generating it.
Timers for classes include methods. Rows are ranked, never added to wall time.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from scripts import pcc_optimization_feedback as feedback
from scripts.pcc_optimization_opportunities import require
from scripts.research.compare_bootstrap_workers import read_workers


def definitions(path):
    durations = defaultdict(Counter)
    for line in path.read_text().splitlines():
        if line.startswith("pcc frontend class method phase "):
            fields = dict(token.split("=", 1) for token in line.split()[5:])
            identity = ("method", fields["module"], fields["class"] + "." + fields["method"],
                        fields["symbol"], fields["route"])
            duration = int(fields["end_ms"]) - int(fields["start_ms"])
        elif line.startswith(("pcc frontend function done ", "pcc frontend class done ")):
            tokens = line.split()
            fields = dict(token.split("=", 1) for token in tokens[4:])
            identity = (tokens[2], fields["module"], fields["name"], "", "")
            duration = int(fields["elapsed_ms"])
        else:
            continue
        require(duration >= 0, "negative definition time")
        durations[identity].update(count=1, ms=duration)
    return durations


def matched(left, right):
    rows = []
    for key in left.keys() & right.keys():
        a, b = left[key], right[key]
        if a["count"] == b["count"]:
            kind, module, name, symbol, route = key
            rows.append(dict(kind=kind, module=module, name=name, symbol=symbol, route=route,
                             occurrences=a["count"], stage1_ms=a["ms"], stage2_ms=b["ms"],
                             delta_ms=b["ms"] - a["ms"]))
    rows.sort(key=lambda r: (-r["delta_ms"], r["module"], r["name"], r["symbol"], r["route"], r["kind"]))
    return dict(matched=len(rows), unmatched=len(left.keys() | right.keys()) - len(rows),
                hottest=rows[:32])


def cohorts(rows, size):
    """Separate workload families before consulting any candidate results."""
    groups = [[], []]
    for row in rows:
        digest = hashlib.sha256(row["module"].encode()).hexdigest()
        groups[int(digest[0], 16) % 2].append((row, digest))
    result = {}
    for label, pool in zip(("train", "holdout"), groups):
        names = [row["module"] for row, _ in pool[:size]]
        result[label] = names
    rest = [(digest, row["module"]) for row, digest in groups[1][size:]]
    result["other"] = [name for digest, name in sorted(rest)[:size]]
    return result


def rank(first, second, count, size=16):
    a, left = read_workers(first, count)
    b, right = read_workers(second, count)
    require(size > 0 and a["target"] == b["target"] and left.keys() == right.keys(),
            "mismatched compiler workload")
    rows = []
    for name in sorted(left):
        h, n = left[name], right[name]
        require(all(h[k] == n[k] for k in ("instructions", "blocks", "fallback_records"))
                and n["fallback_records"] == 0, "IR counters or fallback differ")
        split = n["route"] == "indexed-sidecar" and n.get("backend_route") == "indexed-deferred-sidecar"
        direct = n["route"] == "indexed-native-sections" and "backend_route" not in n
        require(h["route"] == "indexed-native-sections" and "backend_route" not in h
                and (split or direct), "expected direct host and complete indexed native workers")
        row = dict(module=name, index=n["index"], stage1_ms=h["frontend_generate_ms"],
                   stage2_ms=n["frontend_generate_ms"],
                   delta_ms=round(n["frontend_generate_ms"] - h["frontend_generate_ms"], 6))
        # Both clocks include generation and capture. A direct worker also
        # stops its codegen clock after emission, even when retaining PIDX.
        fields = ("manifest_read_ms", "export_view_ms", "parse_ms", "infer_ms", "codegen_ms")
        if split:
            fields += ("decode_ms", "backend_inclusive_ms")
        if all(n.get(k) is not None for k in fields):
            measured = sum(n[k] for k in fields)
            if measured >= 200:
                row.update(export_view_ms=n["export_view_ms"], export_share=n["export_view_ms"] / measured)
        rows.append(row)
    rows.sort(key=lambda r: (-r["delta_ms"], r["module"]))
    exports = sorted((r for r in rows if "export_share" in r), key=lambda r: (-r["export_share"], r["module"]))
    return dict(schema="pcc.bootstrap_frontend_choices.v1", stage1=a, stage2=b,
                tool=feedback.sources(__file__), modules=count, limit=size,
                generation=cohorts(rows, size), export_views=cohorts(exports, size),
                slowest_generation=rows[:size], highest_export_share=exports[:size],
                definitions=matched(definitions(first), definitions(second)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage1", type=Path)
    parser.add_argument("stage2", type=Path)
    parser.add_argument("--modules", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()
    report = rank(args.stage1, args.stage2, args.modules)
    if args.replay:
        feedback.check_replay(report, json.loads(args.replay.read_bytes()), "frontend choices")
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    main()
