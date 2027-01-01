"""Sum the actual stable 128-position scan cost over a physical roster.

Each width is the number of physical ordinal positions, including holes,
not just the number of non-null references or the metered node counter.
For a completed ordinary, unchanged scan of N objects and S positions,
128 times the number of slice calls is at most S + 128N. Restarts,
extension callbacks, lock wait and stop-the-world tail work are separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,linear
from pcc.proof.prelude import Eq,Refl
from pcc.proof.lists import length,total
from pcc.proof.gc_incremental_cost import regular_scan,regular_scan_conserves_positions,stable_scan_completes,stable_scan_call_bound


def calls(widths:list[Nat])->Nat:
    match widths:
        case []:return 0
        case [n,*rest]:
            trace=regular_scan(n,n+1)
            return trace.partials+trace.finals+calls(rest)


def positions(widths:list[Nat])->Nat:
    match widths:
        case []:return 0
        case [n,*rest]:return regular_scan(n,n+1).positions+positions(rest)


def finals(widths:list[Nat])->Nat:
    match widths:
        case []:return 0
        case [n,*rest]:return regular_scan(n,n+1).finals+finals(rest)


def batch_exact_positions(widths:list[Nat])->Eq[positions(widths),total(widths)]:
    match widths:
        case []:return Refl()
        case [n,*rest]:
            end=stable_scan_completes(n,n+1,linear())
            return linear(end.left,regular_scan_conserves_positions(n,n+1),batch_exact_positions(rest))


def batch_finals(widths:list[Nat])->Eq[finals(widths),length(widths)]:
    match widths:
        case []:return Refl()
        case [n,*rest]:
            return linear(stable_scan_completes(n,n+1,linear()).right,batch_finals(rest))


def batch_call_bound(widths:list[Nat])->Eq[128*calls(widths)<=total(widths)+128*length(widths),True]:
    match widths:
        case []:return Refl()
        case [n,*rest]:
            return linear(stable_scan_call_bound(n,n+1,linear()),batch_call_bound(rest))


def two_pass_bound(first:list[Nat],second:list[Nat])->Eq[
        128*(calls(first)+calls(second))<=total(first)+total(second)+128*(length(first)+length(second)),True]:
    return linear(batch_call_bound(first),batch_call_bound(second))
