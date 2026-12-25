"""A real ordinary retaining store in a freshly initialized FUNC field.

The scoped input is a valid caller-owned, nonempty mortal tuple with
ordinary zero flags and a positive stable signed-i64-bounded count.
Configuration and no-log atomic GC0 controls are stable. The destination
is the FUNC's distinct private field at offset 64, explicitly initialized
to null, and no competing mutation or observation occurs. The actual
source increments the tuple once, publishes that edge and reaches the
real old-null release entry. The caller retains its original tuple owner.

No tuple creator, self edge, completed constructor, tracking, registry
membership, mark or terminal release is proved here.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collection import First, Later, Member, Ref
from pcc.proof.collector_refinement import reads_count, reads_flags, reads_ptr
from pcc.proof.described_copy import add_old_result, incremented, reads_number
from pcc.proof.fixed_func_alloc import actual_visitor_contract
from pcc.proof.fixed_owner_slots_source import func_whole
from pcc.proof.func_capture_source import pcc_gc_store_ptr, py_incref
from pcc.proof.heap_safety import Heap, Link as HeapLink, Sound, link_good, perform
from pcc.proof.memory import At, Count, Done, Field, Global, Link, Memory, Null, State, World, cell, put, same_ptr
from pcc.proof.prelude import Eq, Refl, Tt, cong, subst, sym, trans
from pcc.proof.root_transfer import disabled, put_away, put_here, stores_link
from pcc.proof.runtime import Data, Nat, Pi, nonneg, rewrite


def captured(m: Memory, owner: Nat, tuple_: Nat, count: Nat) -> Memory:
    return put(incremented(m,tuple_,count),At(owner,64),0,Link(At(tuple_,0)))


def tuple_retain_result(w: World,m: Memory,tuple_: Nat,count: Nat,
                        atomic_on: Eq[cell(m,Global(22),0),Count(nonneg(1))],
                        no_log: Eq[cell(m,Global(16),0),Count(nonneg(0))],
                        tag: Eq[cell(m,At(tuple_,0),8),Count(nonneg(7))],
                        flags: Eq[cell(m,At(tuple_,0),12),State(disabled())],
                        header: Eq[cell(m,At(tuple_,0),0),Count(nonneg(count))],
                        positive: Eq[0<count,True],
                        fits: Eq[nonneg(count)+nonneg(1)<=nonneg(9223372036854775807),True]) -> Eq[
    py_incref(w,m,At(tuple_,0)),Done(incremented(m,tuple_,count),Tt())]:
    # Tuple tag 7 selects the real accepted inline retain, unlike the
    # described-owner checked tail. The reused add lemma has no globals.
    return rewrite(reads_number(m,Global(22),0,nonneg(1),atomic_on),
        rewrite(reads_number(m,Global(16),0,nonneg(0),no_log),
        rewrite(reads_number(m,At(tuple_,0),8,nonneg(7),tag),
        rewrite(reads_flags(m,At(tuple_,0),12,disabled(),flags),
        rewrite(reads_count(m,At(tuple_,0),0,nonneg(count),header),
        rewrite(add_old_result(m,tuple_,count,header,fits),Refl()))))))


def capture_store_result(w: World,m: Memory,owner: Nat,tuple_: Nat,count: Nat,
                         initialized: Eq[cell(m,Global(20),0),Count(nonneg(1))],
                         selected: Eq[cell(m,Global(21),0),Count(nonneg(0))],
                         atomic_on: Eq[cell(m,Global(22),0),Count(nonneg(1))],
                         no_log: Eq[cell(m,Global(16),0),Count(nonneg(0))],
                         tag: Eq[cell(m,At(tuple_,0),8),Count(nonneg(7))],
                         flags: Eq[cell(m,At(tuple_,0),12),State(disabled())],
                         header: Eq[cell(m,At(tuple_,0),0),Count(nonneg(count))],
                         positive: Eq[0<count,True],
                         fits: Eq[nonneg(count)+nonneg(1)<=nonneg(9223372036854775807),True],
                         empty: Eq[cell(m,At(owner,64),0),Link(Null())]) -> Eq[
    pcc_gc_store_ptr(w,m,At(owner,0),At(owner,64),At(tuple_,0)),
    Done(captured(m,owner,tuple_,count),Tt())]:
    # Only the positive distinct empty own-field case. The target header
    # count update preserves the slot at offset 64, then the actual store
    # publishes the new edge. The actual null-release branch does nothing.
    return rewrite(reads_number(m,Global(20),0,nonneg(1),initialized),
        rewrite(reads_number(m,Global(21),0,nonneg(0),selected),
        rewrite(reads_number(m,Global(16),0,nonneg(0),no_log),
        rewrite(reads_ptr(m,At(owner,64),0,Null(),empty),
        rewrite(tuple_retain_result(w,m,tuple_,count,atomic_on,no_log,tag,flags,header,positive,fits),
        rewrite(stores_link(incremented(m,tuple_,count),At(owner,64),Null(),At(tuple_,0),
            trans(put_away(m,tuple_,0,Count(nonneg(count)+nonneg(1)),owner,64,Refl()),empty)),Refl()))))))


def capture_slot_value(m: Memory,owner: Nat,tuple_: Nat,count: Nat) -> Eq[
    cell(captured(m,owner,tuple_,count),At(owner,64),0),Link(At(tuple_,0))]:
    return put_here(incremented(m,tuple_,count),owner,64,Link(At(tuple_,0)))


def linked_count(h: Heap,owner: Nat,tuple_: Nat) -> Eq[
    perform(h,HeapLink(owner,tuple_)).counts(tuple_),h.counts(tuple_)+1]:
    return rewrite(nat_eq_refl(tuple_),Refl())


def capture_count_agrees(m: Memory,h: Heap,owner: Nat,tuple_: Nat) -> Eq[
    cell(captured(m,owner,tuple_,h.counts(tuple_)),At(tuple_,0),0),
    Count(nonneg(perform(h,HeapLink(owner,tuple_)).counts(tuple_)))]:
    return trans(put_away(incremented(m,tuple_,h.counts(tuple_)),owner,64,Link(At(tuple_,0)),tuple_,0,Refl()),
        trans(put_here(m,tuple_,0,Count(nonneg(h.counts(tuple_))+nonneg(1))),
              cong(lambda c: Count(nonneg(c)),sym(linked_count(h,owner,tuple_)))))


def capture_heap_sound(h: Heap,owner: Nat,tuple_: Nat,sound: Sound[h],
                       owner_live: Eq[h.live(owner),True],tuple_live: Eq[h.live(tuple_),True]) -> Sound[
    perform(h,HeapLink(owner,tuple_))]:
    # This is an edge, not a second external/caller owner or a borrowed root.
    return link_good(h,owner,tuple_,sound,owner_live,tuple_live)


def capture_owners_unchanged(h: Heap,owner: Nat,tuple_: Nat,x: Nat) -> Eq[
    perform(h,HeapLink(owner,tuple_)).owners(x),h.owners(x)]:
    return Refl()


def capture_edge(h: Heap,owner: Nat,tuple_: Nat) -> Member[
    Ref(owner,tuple_),perform(h,HeapLink(owner,tuple_)).edges]:
    return First()


def capture_role_one(owner: Nat) -> Member[Field(At(owner,64),nonneg(1)),func_whole(owner)]:
    # Existing actual fixed-owner visitor lists the capture as the third
    # of the five owning slots, rather than a scalar entry/name word.
    return subst(lambda slots: Member[Field(At(owner,64),nonneg(1)),slots],
                 sym(actual_visitor_contract(owner)),Later(Later(First())))


def other_word_kept(m: Memory,owner: Nat,tuple_: Nat,count: Nat,b: Nat,p: Nat,
                    apart_slot: Eq[same_ptr(At(b,p),At(owner,64)),False],
                    apart_header: Eq[same_ptr(At(b,p),At(tuple_,0)),False]) -> Eq[
    cell(captured(m,owner,tuple_,count),At(b,p),0),cell(m,At(b,p),0)]:
    return trans(put_away(incremented(m,tuple_,count),owner,64,Link(At(tuple_,0)),b,p,apart_slot),
                 put_away(m,tuple_,0,Count(nonneg(count)+nonneg(1)),b,p,apart_header))


class CapturePublication[w: World,m: Memory,h: Heap,owner: Nat,tuple_: Nat](Data):
    """A local retaining-store execution and matching counted heap edge."""
    pass


@dataclass(frozen=True)
class PublishedCapture[w: World,m: Memory,h: Heap,owner: Nat,tuple_: Nat](
    CapturePublication[w,m,h,owner,tuple_]
):
    execution: Eq[
        pcc_gc_store_ptr(w,m,At(owner,0),At(owner,64),At(tuple_,0)),
        Done(captured(m,owner,tuple_,h.counts(tuple_)),Tt())]
    capture_cell: Eq[cell(captured(m,owner,tuple_,h.counts(tuple_)),At(owner,64),0),Link(At(tuple_,0))]
    model_count: Eq[
        cell(captured(m,owner,tuple_,h.counts(tuple_)),At(tuple_,0),0),
        Count(nonneg(perform(h,HeapLink(owner,tuple_)).counts(tuple_)))]
    model_sound: Sound[perform(h,HeapLink(owner,tuple_))]
    owners_unchanged: Pi[Nat,lambda x: Eq[perform(h,HeapLink(owner,tuple_)).owners(x),h.owners(x)]]
    caller_still_owned: Eq[1<=perform(h,HeapLink(owner,tuple_)).owners(tuple_),True]
    added_edge: Member[Ref(owner,tuple_),perform(h,HeapLink(owner,tuple_)).edges]
    visitor_field: Member[Field(At(owner,64),nonneg(1)),func_whole(owner)]


def ordinary_capture_publication(w: World,m: Memory,h: Heap,owner: Nat,tuple_: Nat,
                                 sound: Sound[h],owner_live: Eq[h.live(owner),True],
                                 tuple_live: Eq[h.live(tuple_),True],
                                 distinct_owner: Eq[owner==tuple_,False],
                                 owner_tag: Eq[cell(m,At(owner,0),8),Count(nonneg(9))],
                                 caller_owned: Eq[1<=h.owners(tuple_),True],
                                 initialized: Eq[cell(m,Global(20),0),Count(nonneg(1))],
                                 selected: Eq[cell(m,Global(21),0),Count(nonneg(0))],
                                 atomic_on: Eq[cell(m,Global(22),0),Count(nonneg(1))],
                                 no_log: Eq[cell(m,Global(16),0),Count(nonneg(0))],
                                 tag: Eq[cell(m,At(tuple_,0),8),Count(nonneg(7))],
                                 flags: Eq[cell(m,At(tuple_,0),12),State(disabled())],
                                 header: Eq[cell(m,At(tuple_,0),0),Count(nonneg(h.counts(tuple_)))],
                                 positive: Eq[0<h.counts(tuple_),True],
                                 fits: Eq[nonneg(h.counts(tuple_))+nonneg(1)<=nonneg(9223372036854775807),True],
                                 empty: Eq[cell(m,At(owner,64),0),Link(Null())]) -> CapturePublication[w,m,h,owner,tuple_]:
    """The actual retaining field-store boundary in the ordinary FUNC ctor.

    Source extraction checks the exact call and preceding null write, but
    this theorem takes entry into the valid private retaining-store state
    as a premise. It does not prove the full initialization/constructor,
    tracking, root publication, collector materialization or later release.
    The existing heap is Sound and its target count agrees with memory;
    the local store adds the one owning edge and no new external owner.
    Configuration/counts are stable and no observer or competing mutation
    intervenes across this ordinary selected path.
    """
    return PublishedCapture(
        capture_store_result(w,m,owner,tuple_,h.counts(tuple_),initialized,selected,atomic_on,no_log,
                             tag,flags,header,positive,fits,empty),
        capture_slot_value(m,owner,tuple_,h.counts(tuple_)),
        capture_count_agrees(m,h,owner,tuple_),
        capture_heap_sound(h,owner,tuple_,sound,owner_live,tuple_live),
        lambda x: capture_owners_unchanged(h,owner,tuple_,x),
        caller_owned,capture_edge(h,owner,tuple_),capture_role_one(owner))
