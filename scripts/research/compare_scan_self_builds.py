"""Audit the two elected linear scans in complete PCC self builds.

Run from a checkout with the original study definitions and allocator. The reader does not run a compiler
or import the source code in a receipt. A single cold observation per endpoint
can quantify a difference but cannot establish a reproducible speed change.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from scripts import pcc_optimization_trials as trials
from scripts.pcc_optimization_opportunities import require
from scripts.research import measure_bootstrap_pair as pair
from scripts.tune_scan import algorithms, audit


ALLOCATOR = Path("pcc/backend/self_backend_aarch64_darwin_regalloc.py")
STAGES = ("stage1", "stage2")


def _read(path, seal):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == seal, "receipt changed during comparison")
    return json.loads(data)


def _check_sources(root, policy):
    """Hash the common file set and separately bind the one permitted edit."""
    tree = root / "source"
    original = (trials.ROOT / ALLOCATOR).read_text()
    require(original.count(algorithms.SOURCE) == 1, "allocator body not unique")
    new = algorithms.source(algorithms.Scan(**policy))
    expected = original.replace(algorithms.SOURCE, new).encode()
    actual = tree / ALLOCATOR
    require(actual.read_bytes() == expected, "frozen allocator differs from the elected body")
    shared = {path.relative_to(tree).as_posix(): trials.sha(path)
              for path in sorted(tree.rglob("*")) if path.is_file() and path != actual}
    require("pcc/__main__.py" in shared and "scripts/bootstrap.py" in shared,
            "missing compiler inputs")
    return dict(common=trials.digest(shared), allocator=trials.sha(actual))


def _observation(root, policy):
    checked = pair.review(root)
    require(len(checked["samples"]) == 1, "expected one frozen pair per endpoint")
    sample = checked["samples"][0]
    raw = _read(root / f"pair-{sample['sample']}" / "pair.json", sample["pair_sha256"])
    return dict(source=_check_sources(root, policy), inputs=checked["inputs"],
                identity=checked["identity"], observation=sample,
                stages={k: raw[k] for k in STAGES},
                workers=raw["workers"]["cumulative_worker_ms"],
                counters=raw["workers"]["counters"],
                matching_ir_counts=raw["workers"]["matching_ir_counts"])


def _compare(first, tenth, seal):
    require(first["source"]["common"] == tenth["source"]["common"],
            "sources differ outside the allocator")
    for key in ("target", "modules", "routes", "logical_cpus"):
        require(first["identity"][key] == tenth["identity"][key], "unmatched " + key)
    for observation in (first, tenth):
        for name in STAGES:
            stage = observation["stages"][name]
            require(stage["image_sha256"] == observation["identity"]["image"]
                    and stage["modules"] == observation["matching_ir_counts"]
                    and observation["counters"]["fallback_records"][name] == 0,
                    "self build parity failed")
    deltas = {}
    for name in STAGES:
        x, y = first["stages"][name], tenth["stages"][name]
        deltas[name] = {key: dict(first=x[key], tenth=y[key], delta=y[key] - x[key],
                                  percent=100 * (y[key] / x[key] - 1))
                        for key in ("wall_ms", "compile_ms", "compile_cpu_ms", "compile_tree_rss_bytes")}
    return dict(schema="pcc.tune.scan.self-build.v1", study_sha256=seal,
                scope="one observation per generation, no speed verdict",
                both_admitted=all(row["observation"]["eligible"] for row in (first, tenth)),
                same_runtime=first["inputs"]["runtime"][""] == tenth["inputs"]["runtime"][""],
                first=first, tenth=tenth, changes=deltas)


def compare(report, seal, first, tenth):
    require(first.resolve() != tenth.resolve(), "need independent directories")
    audit.audit(report, seal)
    study = _read(report, seal)
    return _compare(_observation(first, study["first"]), _observation(tenth, study["tenth"]), seal)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--seal", required=True)
    parser.add_argument("--first", required=True, type=Path)
    parser.add_argument("--tenth", required=True, type=Path)
    args = parser.parse_args()
    result = compare(args.report, args.seal, args.first, args.tenth)
    print(json.dumps(result, allow_nan=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
