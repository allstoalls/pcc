"""Ordinary in-range local tracked-count note and its exact projected frame.

For one admitted stable carrier, the valid signed local word starts as the
modeled nonnegative d below 63. The actual helper's selected local update
of one completes with the recorded poststate; no object word, other local
or shared projected global or allocation frontier changes. The premises
model the same stable valid carrier and distinct symbol bindings throughout.
This is not a proof that the caller reaches the note, the rest of tracking,
other carrier contributions, the aggregate census, or whole GC.
"""
from __future__ import annotations

from pcc.proof.collector_refinement import stores_count
from pcc.proof.described_copy import reads_number
from pcc.proof.memory import At, Count, Done, Global, Memory, Out, World, bind, cell, load_number, put
from pcc.proof.prelude import Eq, Refl, Tt, Unit
from pcc.proof.runtime import Int, Nat, linear, nonneg, rewrite
from pcc.proof.tracking_count_note_source import tracked_count_note


def noted(m: Memory, d: Nat) -> Memory:
    return put(m, Global(23), 0, Count(nonneg(d)+nonneg(1)))


def ordinary_range(d: Nat, below: Eq[d<63,True]) -> Eq[
        nonneg(d)+nonneg(1)<nonneg(64) and nonneg(0)-nonneg(64)<nonneg(d)+nonneg(1), True]:
    upper: Eq[nonneg(d)+nonneg(1)<nonneg(64),True] = linear(below)
    lower: Eq[nonneg(0)-nonneg(64)<nonneg(d)+nonneg(1),True] = linear()
    return rewrite(upper,rewrite(lower,Refl()))


def actual_count_result(w: World,m: Memory,d: Nat,below: Eq[d<63,True],
        present: Eq[cell(m,Global(23),0),Count(nonneg(d))]) -> Eq[
        tracked_count_note(w,m,nonneg(1)), Done(noted(m,d),Tt())]:
    return rewrite(reads_number(m,Global(23),0,nonneg(d),present),
        rewrite(ordinary_range(d,below),
        rewrite(stores_count(m,Global(23),0,nonneg(d),nonneg(d)+nonneg(1),present),Refl())))


def note_local_count(m: Memory,d: Nat) -> Eq[cell(noted(m,d),Global(23),0),Count(nonneg(d)+nonneg(1))]:
    return Refl()


def note_heap(m: Memory,d: Nat) -> Eq[noted(m,d).heap,m.heap]:
    return Refl()


def note_heap_word(m: Memory,d: Nat,b: Nat,o: Nat) -> Eq[cell(noted(m,d),At(b,0),o),cell(m,At(b,0),o)]:
    return Refl()


def note_next(m: Memory,d: Nat) -> Eq[noted(m,d).next,m.next]:
    return Refl()


def note_other_global(m: Memory,d: Nat,s: Nat,apart: Eq[s==23,False]) -> Eq[
        cell(noted(m,d),Global(s),0),cell(m,Global(s),0)]:
    return rewrite(apart,Refl())


def note_shared_count(m: Memory,d: Nat,shared: Int,
        before: Eq[cell(m,Global(24),0),Count(shared)]) -> Eq[cell(noted(m,d),Global(24),0),Count(shared)]:
    return before


def note_contribution(d: Nat,shared: Int) -> Eq[
        (nonneg(d)+nonneg(1))+shared, (nonneg(d)+shared)+nonneg(1)]:
    return linear()


# This observation is only the two modeled count words of one carrier and
# the shared counter. It is not the process-wide tracked-object census.
def observed_contribution(m: Memory) -> Out[Int]:
    return bind(load_number(m,Global(23),0),
        lambda n: lambda local: bind(load_number(n,Global(24),0),
                                     lambda n: lambda shared: Done(n,local+shared)))


def old_contribution(m: Memory,d: Nat,shared: Int,
        local: Eq[cell(m,Global(23),0),Count(nonneg(d))],
        prior_shared: Eq[cell(m,Global(24),0),Count(shared)]) -> Eq[
        observed_contribution(m),Done(m,nonneg(d)+shared)]:
    return rewrite(reads_number(m,Global(23),0,nonneg(d),local),
        rewrite(reads_number(m,Global(24),0,shared,prior_shared),Refl()))


def reached_contribution(m: Memory,d: Nat,shared: Int,
        prior_shared: Eq[cell(m,Global(24),0),Count(shared)]) -> Eq[
        observed_contribution(noted(m,d)),Done(noted(m,d),(nonneg(d)+shared)+nonneg(1))]:
    return rewrite(reads_number(noted(m,d),Global(24),0,shared,note_shared_count(m,d,shared,prior_shared)),
        rewrite(note_contribution(d,shared),Refl()))
