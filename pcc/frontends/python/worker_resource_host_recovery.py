"""CPython adapter for callers without a process-tree guard."""

from pcc.frontends.python.worker_resource_plan import (
    STATE_MAX_AGE_SECONDS,
    tree_recovery_bounds,
)


def read_tree_recovery(raw):
    """Keep the legacy host timeout when no sampler supplied a policy."""
    if raw is None:
        return STATE_MAX_AGE_SECONDS, -1.0
    return tree_recovery_bounds(raw)
