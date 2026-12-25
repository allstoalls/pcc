"""Completed ordinary counted caller-to-root handoff, not a new retain.

A valid registered empty private slot takes one live caller-owned base
reference. Initialized GC0 controls are stable with logging disabled, and
no competing mutation or intermediate observation is allowed. The actual
initialized backend read and completed store are source-translated. The
old value is NULL, so the source reaches neither retain nor release.

An owning root and the caller are both counted owners in Heap; moving this
one reference changes its location, not Heap.owners, counts, or borrowed
root bits. The caller gives up the reference; a separate caller ownership
and compiler root completeness argument must establish that premise.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_refinement import reads_ptr
from pcc.proof.described_copy import reads_number
from pcc.proof.heap_safety import Heap, Sound
from pcc.proof.memory import At, Count, Done, Global, Link, Memory, Null, World, cell, put, same_ptr
from pcc.proof.prelude import And, Both, Eq, Refl, Tt, cong, trans
from pcc.proof.root_handoff_source import gc_backend_fast, pcc_gc_store_root_take
from pcc.proof.root_slots import current_root
from pcc.proof.root_transfer import names_base, put_away, put_here, slot_count, stores_link, swapped_count
from pcc.proof.candidate_revalidation import retain
from pcc.proof.runtime import Bool, Fn, Nat, Pi, nonneg, rewrite


def handed(m: Memory, b: Nat, o: Nat, owner: Nat) -> Memory:
    return put(m,At(b,o),0,Link(At(owner,0)))


def ordinary_backend(w: World, m: Memory,
                     initialized: Eq[cell(m,Global(20),0),Count(nonneg(1))],
                     selected: Eq[cell(m,Global(21),0),Count(nonneg(0))]) -> Eq[
    gc_backend_fast(w,m),Done(m,nonneg(0))]:
    return rewrite(reads_number(m,Global(20),0,nonneg(1),initialized),
                   rewrite(reads_number(m,Global(21),0,nonneg(0),selected),Refl()))


def handoff_result(w: World, m: Memory, b: Nat, o: Nat, owner: Nat,
                   initialized: Eq[cell(m,Global(20),0),Count(nonneg(1))],
                   selected: Eq[cell(m,Global(21),0),Count(nonneg(0))],
                   no_log: Eq[cell(m,Global(16),0),Count(nonneg(0))],
                   empty: Eq[cell(m,At(b,o),0),Link(Null())]) -> Eq[
    pcc_gc_store_root_take(w,m,At(b,o),At(owner,0)),Done(handed(m,b,o,owner),Tt())]:
    return rewrite(ordinary_backend(w,m,initialized,selected),
        rewrite(reads_number(m,Global(16),0,nonneg(0),no_log),
        rewrite(reads_ptr(m,At(b,o),0,Null(),empty),
        rewrite(stores_link(m,At(b,o),Null(),At(owner,0),empty),Refl()))))


def root_value(m: Memory, b: Nat, o: Nat, owner: Nat) -> Eq[
    cell(handed(m,b,o,owner),At(b,o),0),Link(At(owner,0))]:
    return put_here(m,b,o,Link(At(owner,0)))


def other_word(m: Memory, b: Nat, o: Nat, owner: Nat, c: Nat, p: Nat,
               separate: Eq[same_ptr(At(c,p),At(b,o)),False]) -> Eq[
    cell(handed(m,b,o,owner),At(c,p),0),cell(m,At(c,p),0)]:
    return put_away(m,b,o,Link(At(owner,0)),c,p,separate)


def caller_to_root_count(m: Memory, b: Nat, o: Nat, owner: Nat, x: Nat,
                         empty: Eq[cell(m,At(b,o),0),Link(Null())]) -> Eq[
    slot_count(Link(At(owner,0)),cell(m,At(b,o),0),x),
    slot_count(Link(Null()),cell(handed(m,b,o,owner),At(b,o),0),x)]:
    # The first member is the one counted reference the caller gives up;
    # the second is the already-registered, previously empty owning root.
    return rewrite(root_value(m,b,o,owner),rewrite(empty,swapped_count(owner,x)))


def owners_preserved(h: Heap, m: Memory, b: Nat, o: Nat, owner: Nat, x: Nat, other: Nat,
                     empty: Eq[cell(m,At(b,o),0),Link(Null())],
                     matches: Eq[h.owners(x),other+slot_count(Link(At(owner,0)),cell(m,At(b,o),0),x)]) -> Eq[
    h.owners(x),other+slot_count(Link(Null()),cell(handed(m,b,o,owner),At(b,o),0),x)]:
    return trans(matches,cong(lambda n: other+n,caller_to_root_count(m,b,o,owner,x,empty)))


def header_preserved(h: Heap, m: Memory, b: Nat, o: Nat, owner: Nat,
                      apart: Eq[same_ptr(At(owner,0),At(b,o)),False],
                      count: Eq[cell(m,At(owner,0),0),Count(nonneg(h.counts(owner)))]) -> Eq[
    cell(handed(m,b,o,owner),At(owner,0),0),Count(nonneg(h.counts(owner)))]:
    return trans(other_word(m,b,o,owner,owner,0,apart),count)


def handoff_sound(w: World, h: Heap, m: Memory, b: Nat, o: Nat, owner: Nat, others: Fn[Nat,Nat],
                  initialized: Eq[cell(m,Global(20),0),Count(nonneg(1))],
                  selected: Eq[cell(m,Global(21),0),Count(nonneg(0))],
                  no_log: Eq[cell(m,Global(16),0),Count(nonneg(0))],
                  empty: Eq[cell(m,At(b,o),0),Link(Null())],
                  apart: Eq[same_ptr(At(owner,0),At(b,o)),False],
                  count: Eq[cell(m,At(owner,0),0),Count(nonneg(h.counts(owner)))],
                  counted: Eq[1<=h.owners(owner),True],
                  live: Eq[h.live(owner),True],
                  before: Pi[Nat,lambda x: Eq[h.owners(x),others(x)+slot_count(Link(At(owner,0)),cell(m,At(b,o),0),x)]],
                  sound: Sound[h]) -> And[
    Eq[pcc_gc_store_root_take(w,m,At(b,o),At(owner,0)),Done(handed(m,b,o,owner),Tt())],
    And[Sound[h],
        And[Eq[cell(handed(m,b,o,owner),At(owner,0),0),Count(nonneg(h.counts(owner)))],
            Pi[Nat,lambda x: Eq[h.owners(x),others(x)+slot_count(Link(Null()),cell(handed(m,b,o,owner),At(b,o),0),x)]]]]
]:
    # No Acquire/Release or borrowed Root move: the two concrete locations
    # account for the same counted owner in the already-sound abstract heap.
    return Both(handoff_result(w,m,b,o,owner,initialized,selected,no_log,empty),
           Both(sound,Both(header_preserved(h,m,b,o,owner,apart,count),
                 lambda x: owners_preserved(h,m,b,o,owner,x,others(x),empty,before(x)))))


def published_root_retained(m: Memory, b: Nat, o: Nat, owner: Nat, selected: Bool,
                            total: Nat, internal: Nat, held: Bool, finalized: Bool) -> Eq[
    retain(selected,total,internal,held,names_base(cell(handed(m,b,o,owner),At(b,o),0),owner),finalized),True]:
    # This is only the value of an already-present root. The separate
    # Handles reconstruction and existing concrete root walker follow.
    return current_root(selected,total,internal,held,finalized,
        names_base(cell(handed(m,b,o,owner),At(b,o),0),owner),
        rewrite(root_value(m,b,o,owner),nat_eq_refl(owner)))
