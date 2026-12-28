"""Who runs which integration test; no compiler execution.

Two groups of tests have a job of their own. The bootstrap owner builds Stage2
and Stage3 and has the whole BOOTSTRAP_SECONDS limit for them. The pressure
owner builds a second runtime archive. Every other integration test is in the
remainder, which parallel jobs divide by file (ci_pytest_shards.py).
"""
from __future__ import annotations

BOOTSTRAP_NODES = (
    "tests/python/gc/test_pcc_bootstrap_full_gc0.py::test_full_three_stage_bootstrap_self_gc0",
)
PRESSURE_MODULE = "tests/python/test_gc_pressure_native.py"
PRESSURE_NODES = tuple(
    PRESSURE_MODULE + "::test_pressure_executes_at_legal_gates_on_every_collector"
    + f"[{backend}-{tracing}]"
    for backend, tracing in ((0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (4, 1))
)
OWNERS = {"bootstrap": BOOTSTRAP_NODES, "pressure": PRESSURE_NODES}
PARTITIONS = ("all", *OWNERS, "remainder")
# Bootstrap qualification is not a speed gate. Both native stages and smoke
# checks need a shared bounded envelope; #60 x64 alone spent 3543 s in Stage2.
# Keep the independent performance target and other partition limits unchanged.
BOOTSTRAP_SECONDS = 9000
INTEGRATION_SECONDS = 3600
ORDINARY_SHARD_SECONDS = 5400
INTEGRATION_SHARD_SECONDS = 7200


def marker_timeout(marker, partition="all"):
    """Return the exact bounded deadline for each independent partition."""
    if marker == "not integration" and partition == "all":
        return ORDINARY_SHARD_SECONDS
    if marker == "integration" and partition in PARTITIONS:
        if partition == "bootstrap":
            return BOOTSTRAP_SECONDS
        return INTEGRATION_SHARD_SECONDS if partition == "remainder" else INTEGRATION_SECONDS
    raise ValueError("invalid marker partition")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical_node(node):
    # Only xdist's loadgroup suffix is stripped; test names/parameters stay exact.
    return node.split("@", 1)[0]


def partition_inventory(expected, selected, partition, files=None):
    """Return the expected, selected and transferred nodes of one job.

    ``files`` are the test files of a job that collects only some of them. An
    owned test whose file is among them must be present, so that a renamed
    owner cannot silently run nowhere.
    """
    require(partition in PARTITIONS, "unknown integration partition")
    require(len(expected) == len(set(expected)) and len(selected) == len(set(selected)),
            "duplicate node in inventory")
    if partition == "all":
        return list(expected), list(selected), []
    if partition in OWNERS:
        require(len(expected) == len(OWNERS[partition])
                and {canonical_node(node) for node in expected} == set(OWNERS[partition]),
                f"the {partition} owner must collect exactly its own nodes")
        return list(expected), list(selected), []
    owners = {node for nodes in OWNERS.values() for node in nodes
              if files is None or node.split("::")[0] in files}
    transferred = [node for node in expected if canonical_node(node) in owners]
    require(len(transferred) == len(owners) and {canonical_node(node) for node in transferred} == owners,
            "every test with an owner must be present exactly once")
    return ([node for node in expected if canonical_node(node) not in owners],
            [node for node in selected if canonical_node(node) not in owners], transferred)
