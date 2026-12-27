"""Bind the production sixteen-granule reservation and count transitions."""
import ast
import hashlib
import sys

from pcc.proof.extract_allocator_rehash import translate as validate_grow, SOURCE, GROW
from pcc.proof.extract_allocator_radix_publish import FINGERPRINTS
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

RESERVE = "b8f870b67de5359aa653d9f4c196b6bf2512bec690e08300122f9b07031cff09"


def translate(allocator=SOURCE):
    validate_grow(allocator)
    tree = ast.parse(allocator.read_text())
    validate_bindings(tree, {
        **{n: ("pcc.unsafe", n) for n in ("global_load_ptr", "ptr_is_null", "load_i64", "global_addr")},
        "_granule_reserve_locked": ("function", "_granule_reserve_locked"),
        "_granule_grow": ("function", "_granule_grow"),
    })
    if hashlib.sha256(normalized(function(tree,"_granule_reserve_locked")).encode()).hexdigest()!=RESERVE:
        raise ValueError("unsupported actual granule reservation")
    return '''"""Source-bound sixteen-granule reservation.
Actual reserve AST: ''' + RESERVE + '''
Actual grow AST: ''' + GROW + '''
Actual registration AST: ''' + FINGERPRINTS["_granule_register_slab_layout_locked"] + '''
Actual bind AST: ''' + FINGERPRINTS["_granule_bind_new_locked"] + '''

Exclusive allocator owner, stable valid storage and nonnegative count.
The normal registration calls reserve(16) before any visible bind. A
null table initially has cap 256 and count zero. For an existing table,
cap is 2*half, with half at least 128, and occupied slots <= half.
The growing loop operates on these natural capacities; the explicit
machine bounds in the proof admit the nonwrapping i64 allocation
calculation. Allocation success, valid pointer/address interpretation,
initial table zeroing, and global live-key/chain induction are separate.
A rehash cannot increase occupancy; its live count must be related to
the old physical slots. The following bind projection counts actual
fresh empty slots only, not reused tombstones.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool
from pcc.proof.loops import runs
from pcc.proof.lists import append


def reserve_loop(count: Nat,half: Nat) -> Nat:
    return runs(lambda cap:cap//2<count+16,lambda cap:cap*2,2,2*half)


def reserve_half(count: Nat,half: Nat) -> Nat:
    if half<count+16:
        return 2*half
    return half


def scale(base: Nat,steps: Nat) -> Nat:
    match steps:
        case 0:
            return base
        case _:
            return scale(2*base,steps-1)


def grow_loop(base: Nat,steps: Nat) -> Nat:
    return runs(lambda cap:cap<scale(base,steps),lambda cap:2*cap,steps+1,base)


def physical_rows(n: Nat) -> list[Nat]:
    match n:
        case 0:
            return []
        case _:
            return append(physical_rows(n-1),[n-1])


def advance(count: Nat,fresh: list[Bool]) -> Nat:
    match fresh:
        case []:
            return count
        case [head,*rest]:
            if head:
                return advance(count+1,rest)
            return advance(count,rest)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
