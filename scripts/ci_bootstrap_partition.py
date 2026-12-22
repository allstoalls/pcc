"""Exact ownership and one shared integration budget; no compiler execution."""
from __future__ import annotations

import math

BOOTSTRAP_NODES = (
    "tests/python/gc/test_pcc_bootstrap_full_gc0.py::test_full_three_stage_bootstrap_self_gc0",
)
PARTITIONS = ("all", "bootstrap", "remainder")
# One envelope per platform for Stage2, Stage3 and the remaining integration tests.
INTEGRATION_SECONDS = 3600
PRESSURE_MODULE = "tests/python/test_gc_pressure_native.py"
PRESSURE_NODES = tuple(
    PRESSURE_MODULE + "::test_pressure_executes_at_legal_gates_on_every_collector"
    + f"[{backend}-{tracing}]"
    for backend, tracing in ((0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (4, 1))
)
RUNTIME_PHASES = ("all", "ordinary", "pressure")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical_node(node):
    # Only xdist's loadgroup suffix is stripped; test names/parameters stay exact.
    return node.split("@", 1)[0]


def partition_inventory(expected, selected, partition):
    require(partition in PARTITIONS, "unknown integration partition")
    require(len(expected) == len(set(expected)) and len(selected) == len(set(selected)),
            "duplicate node in inventory")
    if partition == "all":
        return list(expected), list(selected), []
    owners = set(BOOTSTRAP_NODES)
    expected_owned = [node for node in expected if canonical_node(node) in owners]
    require(len(expected_owned) == len(owners) and {canonical_node(node) for node in expected_owned} == owners,
            "the single bootstrap owner must be present exactly once")
    if partition == "bootstrap":
        require(len(expected) == len(owners), "unexpected node in bootstrap owner collection")
        return list(expected), list(selected), []
    transferred = expected_owned
    remaining = [node for node in expected if canonical_node(node) not in owners]
    kept = [node for node in selected if canonical_node(node) not in owners]
    require(not set(remaining) & set(transferred) and set(remaining) | set(transferred) == set(expected),
            "integration ownership is not a disjoint complete partition")
    return remaining, kept, transferred


def runtime_phase_inventory(expected, selected, phase):
    """Move only the six original pressure nodes to their own runtime owner."""
    require(phase in RUNTIME_PHASES, "unknown runtime phase")
    require(len(expected) == len(set(expected)) and len(selected) == len(set(selected)),
            "duplicate node in runtime inventory")
    if phase == "all":
        return list(expected), list(selected), []
    owners = set(PRESSURE_NODES)
    owned = [node for node in expected if canonical_node(node) in owners]
    require(len(owned) == 6 and {canonical_node(node) for node in owned} == owners,
            "the original six pressure nodes must all be present exactly once")
    if phase == "pressure":
        require(len(expected) == 6, "unexpected node in pressure owner collection")
        return list(expected), list(selected), []
    return ([node for node in expected if canonical_node(node) not in owners],
            [node for node in selected if canonical_node(node) not in owners], owned)


def combine_runtime_inventory(ordinary, pressure):
    """Union actual inventories only after both strict phase summaries pass."""
    require(ordinary.get("runtime_phase") == "ordinary"
            and pressure.get("runtime_phase") == "pressure", "invalid runtime ownership pair")
    require(ordinary["partition"] == "remainder"
            and pressure.get("partition", "all") == "all", "invalid runtime owner partitions")
    owned, rest = set(pressure["selected"]), set(ordinary["selected"])
    canonical_owned = {canonical_node(node) for node in owned}
    canonical_rest = {canonical_node(node) for node in rest}
    require(owned == {node + "@gc_pressure_native" for node in PRESSURE_NODES},
            "pressure inventory is not the exact six nodes")
    # Repository gates run before loadgroup. An ordinary-phase gated pressure
    # node may never acquire @gc_pressure_native, whereas its executing owner
    # does. Only that scheduler suffix is normalized; parameters remain exact.
    allowed = set(PRESSURE_NODES) | {node + "@gc_pressure_native" for node in PRESSURE_NODES}
    require(all(node in allowed for node in ordinary["pressure_transferred"])
            and all(node in allowed for node in ordinary["original_expected"]
                    if canonical_node(node) in canonical_owned),
            "unknown pressure scheduler group in transferred or original inventory")
    require(canonical_owned == {canonical_node(node) for node in ordinary["pressure_transferred"]}
            and len(ordinary["pressure_transferred"]) == 6 and not canonical_owned & canonical_rest,
            "runtime owners overlap or transferred nodes differ")
    expected, _, transferred = partition_inventory(
        ordinary["original_expected"], [], "remainder")
    ordinary_expected = [node for node in expected if canonical_node(node) not in canonical_owned]
    require(rest == set(ordinary_expected) and ordinary["expected"] == ordinary_expected,
            "ordinary runtime owner node or scheduler group differs")
    canonical_expected = {canonical_node(node) for node in expected}
    require(len(canonical_expected) == len(expected) and len(canonical_rest) == len(rest)
            and canonical_owned | canonical_rest == canonical_expected,
            "runtime owners do not cover the complete remainder")
    return {"partition": "remainder", "marker": "integration", "expected": expected,
            "selected": list(expected),
            "original_expected": ordinary["original_expected"], "transferred": transferred,
            "runtime_phase_nodes": {"pressure": pressure["selected"], "ordinary": ordinary["selected"]},
            "gated_out": [], "unexpected": []}


def remaining_seconds(owner, *, source, producer, platform, manifest_sha256, guard):
    """Account the original integration seconds once, including owner guard cleanup.

    The artifact is downloaded by exact same-run/platform name. Unknown or
    malformed receipts cannot grant a fresh budget. A failed owner may still
    leave time for remainder coverage, but never yields a combined PASS.
    """
    require(owner.get("partition") == "bootstrap" and owner.get("marker") == "integration",
            "not a bootstrap owner receipt")
    require(owner.get("source") == source and owner.get("producer") == producer
            and owner.get("platform") == platform
            and owner.get("manifest_sha256") == manifest_sha256,
            "bootstrap owner source/run/attempt/platform/input differs")
    require(owner.get("timeout_s") == INTEGRATION_SECONDS
            and owner.get("status") in ("PASS", "FAIL"), "owner not terminal under original budget")
    elapsed = owner.get("guard_elapsed_s")
    require(type(elapsed) in (int, float) and math.isfinite(elapsed) and elapsed >= 0,
            "invalid owner elapsed time")
    windows = platform == "windows-x86_64"
    guard_elapsed = guard.get("seconds" if windows else "elapsed_s")
    require(guard.get("requested_timeout" if windows else "timeout_s") == INTEGRATION_SECONDS,
            "owner guard original timeout differs")
    terminals = ("COMPLETE", "FAIL") if windows else ("COMPLETE", "TIMEOUT", "MEMORY_LIMIT", "INTERRUPTED", "SAMPLER_ERROR")
    require(guard.get("status") in terminals, "owner guard is not terminal")
    require(type(guard_elapsed) in (int, float) and math.isfinite(guard_elapsed)
            and 0 <= guard_elapsed <= elapsed, "owner elapsed undercounts or lacks guard elapsed")
    if owner["status"] == "PASS":
        require(guard["status"] == "COMPLETE" and guard.get("returncode") == 0,
                "owner PASS contradicts guard terminal result")
    remaining = math.floor(INTEGRATION_SECONDS - elapsed)
    require(remaining > 0, "BUDGET_EXHAUSTED: integration remainder UNRUN")
    return remaining


def verify_union(owner, remainder):
    require(owner["partition"] == "bootstrap" and remainder["partition"] == "remainder",
            "invalid ownership pair")
    owned, rest, original = map(set, (owner["selected"], remainder["selected"], remainder["original_expected"]))
    require(len(owner["selected"]) == len(BOOTSTRAP_NODES)
            and {canonical_node(node) for node in owned} == set(BOOTSTRAP_NODES),
            "owner inventory is not the exact single bootstrap node")
    require(owned == set(remainder["transferred"]) and not owned & rest and owned | rest == original,
            "owner and remainder do not cover the original integration inventory exactly")
