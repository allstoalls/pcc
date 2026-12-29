"""Bind private post-verdict work and both all-depth handoffs to actual GC0."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof import extract_collection_entry as entry
from pcc.proof import extract_table_callback_handoff as table
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
HASHES = {
    "_collect": "3962ab3edced17a8a9de5e55c79647c87a4a19a7014b0a955056ddb4747e524e",
    "_settle_value_only_clear": "d462b5219ab869996fa7b7a766d6a11fabf3811bfd38815f0603c0bc7e95f641",
    "_finish_subset": "6ad753cc89654c7b67af3b70f7ed121a7be9053b6f44a71a53893ea53a39fe2f",
    "_append_dropped_holds": "0a5557aa340ac019b3a1d107299ab0a2c814959e0464296a0ebd41073d530585",
    "_prepare_subset": "567b2d55a950b4e9d64f3da477419f82424329c954409a34f804d33417e861f6",
    "_subset_node": "f10327d053ea4e686cc97c63d8335961c92adb69045180d3e2aa7cc0d61b0ed6",
}


def translate(root=ROOT):
    root = Path(root)
    tree = ast.parse((root / "freestanding_gc_backend0_collector.py").read_text())
    validate_bindings(tree, {name: ("function", name) for name in HASHES})
    for name, wanted in HASHES.items():
        if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != wanted:
            raise ValueError("unsupported private release source: " + name)
    table.translate(root)
    # Verify complete tail, including the original collecting clear and
    # first collector-level unlock/resume, before any private raw drain.
    body = [ast.unparse(s) for s in function(tree, "_collect").body]
    tail = entry.SUCCESS_FINISH + [
        "i = 0",
        "while i < collected:\n    free(load_ptr(unreachable, i * 8))\n    i = i + 1\n    if i & _RETIRED_NODE_POLL_INTERVAL - 1 == 0:\n        pcc_thread_safepoint()",
        "free(unreachable)",
    ] + entry.PRIVATE_TAIL
    if body[-len(tail):] != tail:
        raise ValueError("private tail order or operation changed")
    return '''"""Actual private release after completed verdict.

After _finish_subset removes the independently allocated subset record
array from its globals, collecting=0, dematerialize, and the collector
drops its own table/world levels. Detached node pointers are drained and
the raw array is freed. The independently allocated survivor array owns
one original RC hold per entry, including dropped identities; held bits
were cleared before release and it is not a published root-list object.
If there are survivors or deferred last-drop owners, every remaining borrowed table/world level is
released before decref, then precisely restored afterwards. The zero
case does not release caller levels. Private allocation disjointness and
the actual RC accounting throughout mutator steps are premises, not
consequences of syntax alone.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool
from pcc.proof.table_callback_handoff_source import (
    unlock_steps, lock_steps, world_release_steps, world_stop_steps,
)


def release_needed(survivors: Nat,drops: Nat) -> Bool:
    return survivors>0 or drops>0


def table_at_release(survivors: Nat,drops: Nat,depth: Nat) -> Nat:
    return unlock_steps(depth,depth) if release_needed(survivors,drops) else depth


def world_at_release(survivors: Nat,drops: Nat,depth: Nat) -> Nat:
    return world_release_steps(depth,depth) if release_needed(survivors,drops) else depth


def table_at_return(survivors: Nat,drops: Nat,depth: Nat) -> Nat:
    return lock_steps(depth,table_at_release(survivors,drops,depth)) if release_needed(survivors,drops) else depth


def world_at_return(survivors: Nat,drops: Nat,depth: Nat) -> Nat:
    return world_stop_steps(depth,world_at_release(survivors,drops,depth)) if release_needed(survivors,drops) else depth
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
