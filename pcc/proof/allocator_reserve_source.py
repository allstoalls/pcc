"""Source-bound sixteen-granule reservation.
Actual reserve AST: b8f870b67de5359aa653d9f4c196b6bf2512bec690e08300122f9b07031cff09
Actual grow AST: 22ff5d5d363998c26d1052970905db0eee5a7a95973eb04e7d4d41aef20ed721
Actual registration AST: 9149f5d88048ec432b46e83d05c2a41c5f17d72f0982036e59b9eb371896f954
Actual bind AST: 32391bd1806560e08647781499c2dd205d1237b8d8f4880af0c0a264acc136f9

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
