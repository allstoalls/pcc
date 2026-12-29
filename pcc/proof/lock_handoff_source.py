"""Local physical transfer effects from the actual lock operations.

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
