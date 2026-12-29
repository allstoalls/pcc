"""Source binding for physical graph ownership and table prefix handoff."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
FILES = {
    "freestanding_gc_tracking.py": {
        "_tracked_shard_lock": "28e80681e055e41cb4fdd8b2eb00261361ef426d998b29e159985863dc53771d",
        "_tracked_shard_unlock": "6c767d965814b2556cfe9d2cdfbd9dee22e4c4c82deb86cba27ee25070240842",
        "pcc_gc_default_table_lock": "2402eefdffedb458e29991c5b5ecff64edb9adebdee03cc6f461f3a6ccd9c951",
        "pcc_gc_default_table_unlock": "5183ea126c009973fbacd5488c0392a3913d96e52cfc943568595cefcb7771b7",
        "_tracked_table_owned_by_current": "8120d6ab519ac4f91695668ee099ef4be404b58052ebc60ce883d2a20b75df64",
        "_tracked_shard_address": "056809cc514775b1509b9f4e228ebc1bbad8f81a7958c684c785629b5e85479c",
    },
    "freestanding_thread_kernel_pthread.py": {
        "_graph_wait_acquire": "55f81a5ca5691a290a86d3d8018b84cafa876c8a73b5f6844cd75286090401ed",
        "_graph_wait_release": "820742df868d88edba78f9d3d0d80fce13851c981c35c7af1bd897c4b7e0da67",
        "_graph_wait_follow": "adbd2ed81bcf0bcb395330126b947293688f7b0932d8fba549311678b0a49945",
        "_graph_wait_context": "73d7cd94cbcc5cfbee01c6c20665417e32b7f2ecd96a4e2198a21f3676f0acb1",
        "_graph_wait_node": "d67075559dbd5dc01017ed765e9b44f210a5aac2628c54428748f4683e0230c7",
        "pcc_thread_graph_lock_acquire_for": "7f4d005e07ed0bd2fea18ed243c91f1be9fc39090dcf58ef94ff4ed84838b302",
        "pcc_thread_graph_lock_release": "955efcba42291f1c6c53c9bde2f66cfb597638829d1ce96975a61670f3c01bbf",
    },
}
CONSTANTS = {
    "freestanding_gc_tracking.py": {"_SHARD_COUNT": 32, "_SHARD_STRIDE": 128, "_SHARD_LOCK": 0},
    "freestanding_thread_kernel_pthread.py": {
        "_GRAPH_WAIT_NEXT": 0, "_GRAPH_WAIT_READY": 8, "_GRAPH_READY_OWNER": 1,
        "_GRAPH_READY_ASLEEP": 2, "_GRAPH_READY_HEAD": 3, "_GRAPH_CONTEXT_TAIL": 16,
    },
}


def translate(root=ROOT):
    for file, hashes in FILES.items():
        tree = ast.parse((Path(root) / file).read_text())
        validate_bindings(tree, {n: ("function", n) for n in hashes})
        for n, expected in hashes.items():
            if hashlib.sha256(normalized(function(tree, n)).encode()).hexdigest() != expected:
                raise ValueError("unsupported lock handoff source: " + n)
        for n, value in CONSTANTS[file].items():
            matches = [s.value for s in tree.body if isinstance(s, ast.AnnAssign)
                       and isinstance(s.target, ast.Name) and s.target.id == n]
            if len(matches) != 1 or not isinstance(matches[0], ast.Constant) or matches[0].value != value:
                raise ValueError("unsupported lock constant: " + n)
    return '''"""Local physical transfer effects from the actual lock operations.

The tracked-table outer loop takes exactly its next prefix shard on CAS
success and releases the previously acquired prefix in reverse order on
failure. On final unlock it clears ownership before releasing all 32
shards and exits no-park last. A nested acquire/release changes depth
only. The successful graph-ready CAS changes zero to OWNER, retaining
word=1; ASLEEP prevents that CAS, and the predecessor stores word=0
before waking the follower as HEAD. A HEAD competes with every direct
CAS. Registration, node lifetime and linked-successor identity are
separate premises of these local atomic transitions.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat


def shards() -> Nat:
    return 32


def shard_address(base: Nat,alignment: Nat,index: Nat) -> Nat:
    return base+alignment+index*128


def table_acquire_depth(depth: Nat) -> Nat:
    return depth+1


def table_release_depth(depth: Nat) -> Nat:
    return depth-1 if depth!=0 else 0


def table_level(depth: Nat) -> Nat:
    return 0 if depth==0 else 1


def acquire_prefix(owned: Bool,index: Nat,prefix: Nat) -> Bool:
    return owned or index==prefix


def release_prefix(owned: Bool,index: Nat,prefix: Nat) -> Bool:
    return owned and not (index==prefix)


def ready_owner() -> Nat:
    return 1


def ready_asleep() -> Nat:
    return 2


def ready_head() -> Nat:
    return 3


def grant_succeeds(ready: Nat) -> Bool:
    return ready==0


def sleep_succeeds(ready: Nat) -> Bool:
    return ready==0


def grant_ready(ready: Nat) -> Nat:
    return ready_owner() if grant_succeeds(ready) else ready


def sleep_ready(ready: Nat) -> Nat:
    return ready_asleep() if sleep_succeeds(ready) else ready


def release_word(ready: Nat) -> Nat:
    return 1 if grant_succeeds(ready) else 0


def poll_observed_owner(ready: Nat) -> Bool:
    return ready!=0


def may_take_word(word: Nat) -> Bool:
    return word==0
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
