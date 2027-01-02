"""Audit the two elected linear scans in complete PCC self builds.

Run from a checkout with the original study definitions and allocator. The
reader never runs a compiler or imports the code in a receipt. One cold run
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


def _module_hashes(objects, modules, source, kind):
    """Keep raw identity. Compare a separate copy with the source prefix removed."""
    prefix = (str(source) + "/").encode()
    # PIDX contains escaped string literals. PCO contains decoded paths.
    encoded = b"".join(b"\\\\%02X" % byte for byte in prefix)
    raw, diagnostic = {}, {}
    for name, row in modules.items():
        index, _, pidx_size, pco_size = row
        path = objects / f"module_{index}.direct.{kind}"
        data = path.read_bytes()
        expected = pidx_size if kind == "pidx" else pco_size
        require(len(data) == expected > 0, "module size changed after indexing")
        raw[name] = hashlib.sha256(data).hexdigest()
        view = data.replace(prefix, b"<source>/").replace(encoded, b"<escaped-source>/")
        diagnostic[name] = hashlib.sha256(view).hexdigest()
    return raw, diagnostic


def _module_changes(left, right):
    raw, diagnostic = left
    other_raw, other_diagnostic = right
    require(raw.keys() == other_raw.keys() == diagnostic.keys() == other_diagnostic.keys(),
            "native module sets differ")
    changes = sorted(k for k in raw if diagnostic[k] != other_diagnostic[k])
    return dict(modules=len(raw), raw_differences=sum(raw[k] != other_raw[k] for k in raw),
                first=trials.digest(raw), tenth=trials.digest(other_raw),
                differences_after_source_prefix=len(changes),
                examples={k: [raw[k], other_raw[k]] for k in changes[:8]})


def _native_modules(root, arm):
    from scripts.research.index_bootstrap_workers import index

    run = root.resolve() / f"pair-{arm['observation']['sample']}"
    inventory = index(run)
    require(inventory["revision"] == arm["inputs"]["revision"]
            and inventory["named"] == arm["matching_ir_counts"], "unexpected worker inventory")
    pid = Path(inventory["root"]).name.rsplit(".", 1)[-1]
    objects = run / "images" / ("pcc2.pcc-pco." + pid)
    return {kind: _module_hashes(objects, inventory["by_name"], run.parent / "source", kind)
            for kind in ("pidx", "pco")}


def compare(report, seal, first, tenth, *, compare_modules=False):
    require(first.resolve() != tenth.resolve(), "need independent directories")
    audit.audit(report, seal)
    study = _read(report, seal)
    result = _compare(_observation(first, study["first"]), _observation(tenth, study["tenth"]), seal)
    if compare_modules:
        left = _native_modules(first, result["first"])
        right = _native_modules(tenth, result["tenth"])
        result["native_modules"] = {k: _module_changes(left[k], right[k]) for k in left}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--seal", required=True)
    parser.add_argument("--first", required=True, type=Path)
    parser.add_argument("--tenth", required=True, type=Path)
    parser.add_argument("--compare-modules", action="store_true",
                        help="also compare the retained Stage2 PIDX and PCO files")
    args = parser.parse_args()
    result = compare(args.report, args.seal, args.first, args.tenth,
                     compare_modules=args.compare_modules)
    print(json.dumps(result, allow_nan=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
