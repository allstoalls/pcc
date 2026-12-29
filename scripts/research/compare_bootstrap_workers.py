"""Compare completed indexed workers even when Stage2 emits in a separate pool."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.pcc_optimization_opportunities import module_metrics, require, worker_window


def read_workers(log, count, *, width=None):
    data = log.read_bytes()
    identity = {}
    lines = data.decode().splitlines()
    modules = module_metrics(lines, identity, count)
    require(modules and not any(m["route"] == "indexed-sidecar" and "backend_route" not in m
                                for m in modules.values()), "missing indexed backend timings")
    routes = Counter(m.get("backend_route", m["route"]) for m in modules.values())
    require(len(routes) == 1, "mixed worker routes")
    if width is not None:
        # No coordinator clock here. Only use the span between admission events.
        window, _ = worker_window(lines, None, False, None, width=width)
        if window:
            per_module = 2 if next(iter(routes)) in (
                "indexed-deferred-sidecar", "indexed-sidecar-backend",
            ) else 1
            require(window["attempts"].get("retire") == count * per_module,
                    "expected complete singleton admissions for the worker width")
            identity["worker_window"] = window
    return dict(identity, log_sha256=sha256(data).hexdigest(), routes=dict(routes)), modules


def compare(stage1, stage2, count, *, width=None):
    require(count > 0, "expected positive module count")
    first, left = read_workers(stage1, count, width=width)
    second, right = read_workers(stage2, count, width=width)
    require(first["target"] == second["target"], "stage targets differ")
    require(left.keys() == right.keys(), "stage module names differ")
    counters = ("instructions", "blocks", "fallback_records")
    metrics = ("manifest_read_ms", "export_view_ms", "parse_ms",
               "infer_ms", "frontend_generate_ms", "capture_ms", "decode_ms",
               "backend_inclusive_ms", "prepare_verify_ms", "prepare_layout_ms",
               "stackmap_plan_ms", "function_emit_inclusive_ms", "backend_finalize_ms",
               "object_encode_ms", "object_write_ms")

    def total(rows, key):
        if all(row.get(key) is not None for row in rows.values()):
            return round(sum(row[key] for row in rows.values()), 6)
        return None

    def pair(key):
        a, b = total(left, key), total(right, key)
        delta = None if a is None or b is None else round(b - a, 6)
        return dict(stage1=a, stage2=b, delta=delta)

    return {
        "scope": "Matched modules. Worker times overlap and include nested phases. "
                 "Compare wall time, CPU, memory and images separately.",
        "modules": count, "stage1": first, "stage2": second,
        "matching_ir_counts": sum(all(left[k][c] == right[k][c] for c in counters) for k in left),
        "counters": {key: pair(key) for key in counters},
        "cumulative_worker_ms": {key: pair(key) for key in metrics},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage1", type=Path)
    parser.add_argument("stage2", type=Path)
    parser.add_argument("--modules", type=int, required=True, help="multi_files from the paired profiles")
    parser.add_argument("--width", type=int, help="shared concurrency limit for singleton worker pools")
    args = parser.parse_args()
    try:
        print(json.dumps(compare(args.stage1, args.stage2, args.modules, width=args.width), indent=2))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
