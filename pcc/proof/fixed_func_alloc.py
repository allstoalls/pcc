"""One ordinary successful fresh FUNC allocation, before constructor writes.

The translated runtime takes a safepoint/notes allocation (the external
Host.gate), obtains a logical fresh private block, clears its requested
extent, sets the three header fields, and publishes the cell.  The theorem
is conditional on a stable GC0 policy, actual fresh small-cell success,
successful payload-preserving publication, a valid fixed object layout and
exclusive execution with no intermediate observation.  This proves neither
the allocator's physical generation/CAS nor compiler rooting, constructor
fills, tracking, final release or concurrent collection. The abstract Heap
is related to the post-gate memory, not assumed unchanged across the gate.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_counted_alloc import blank, blank_word, clears, has_room, writes_zero
from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_refinement import reads_ptr
from pcc.proof.described_copy import reads_number
from pcc.proof.fixed_func_alloc_source import (
    allocate_inner_position, allocator_branch_position, flags_position, func_initial_flags,
    func_requested_size, func_type_tag, header_extent, ordinary_func_alloc,
    pcc_allocator_object_size_class, publish_position, refcount_position, return_position,
    tag_position, zero_inner_position,
)
from pcc.proof.fixed_owner_slots import func_expected_ownership, func_fixed_contract, func_release_contract, func_whole_contract, owned_fields
from pcc.proof.fixed_owner_slots_source import func_whole
from pcc.proof.heap_safety import Allocate, Heap, Sound, allocate_good, perform
from pcc.proof.memory import At, Count, Done, Field, Global, Link, Memory, Null, Slot, State, World, Zero, as_ptr, cell, load_ptr, put, same_ptr
from pcc.proof.prelude import And, Both, Cons, Eq, List, Nil, Refl, cong, subst, sym, trans
from pcc.proof.root_transfer import disabled, put_away, put_here
from pcc.proof.runtime import Data, Nat, nonneg, rewrite


def actual_request() -> Eq[func_requested_size(), 96]:
    return Refl()


def actual_type() -> Eq[func_type_tag(), 9]:
    return Refl()


def actual_flags() -> Eq[func_initial_flags(), 0]:
    return Refl()


def actual_header() -> Eq[header_extent(), 16]:
    return Refl()


def actual_small_cell(w: World, h: Host, m: Memory) -> Eq[
    pcc_allocator_object_size_class(w,h,m,nonneg(func_requested_size())),
    Done(m,nonneg(128))
]:
    return Refl()


def initialized_before_publication() -> Eq[
    allocate_inner_position() < zero_inner_position() and
    allocator_branch_position() < refcount_position() and
    refcount_position() < tag_position() and tag_position() < flags_position() and
    flags_position() < publish_position() and publish_position() < return_position(), True
]:
    return Refl()


def after_count(n: Memory) -> Memory:
    return put(blank(n,96),At(n.next,0),0,Count(nonneg(1)))


def after_tag(n: Memory) -> Memory:
    return put(after_count(n),At(n.next,0),8,Count(nonneg(9)))


def headed(n: Memory) -> Memory:
    return put(after_tag(n),At(n.next,0),12,State(disabled()))


def tag_was_zero(n: Memory) -> Eq[cell(after_count(n),At(n.next,0),8),Zero()]:
    return trans(put_away(blank(n,96),n.next,0,Count(nonneg(1)),n.next,8,Refl()),blank_word(n,96,8,Refl()))


def flags_were_zero(n: Memory) -> Eq[cell(after_tag(n),At(n.next,0),12),Zero()]:
    return trans(put_away(after_count(n),n.next,8,Count(nonneg(9)),n.next,12,Refl()),
                 trans(put_away(blank(n,96),n.next,0,Count(nonneg(1)),n.next,12,Refl()),
                       blank_word(n,96,12,Refl())))


def allocates(w: World, h: Host, m: Memory, n: Memory,
              gate_result: Eq[h.gate(m),n],
              room: Eq[w.room(n.next),True],
              no_log: Eq[n.globals(16),Count(nonneg(0))],
              frozen: Eq[n.globals(17),Count(nonneg(1))],
              no_debug: Eq[n.globals(18),Count(nonneg(0))],
              no_retired: Eq[n.globals(19),Link(Null())],
              published: Eq[h.publish(At(n.next,0)),nonneg(1)]) -> Eq[
                  ordinary_func_alloc(w,h,m),Done(headed(n),At(n.next,0))]:
    return rewrite(gate_result,
        rewrite(reads_number(n,Global(16),0,nonneg(0),no_log),
        rewrite(reads_number(n,Global(17),0,nonneg(1),frozen),
        rewrite(has_room(w,n,96,room),
        rewrite(clears(n,96,Refl()),
        rewrite(writes_zero(blank(n,96),n.next,0,Count(nonneg(1)),blank_word(n,96,0,Refl())),
        rewrite(writes_zero(after_count(n),n.next,8,Count(nonneg(9)),tag_was_zero(n)),
        rewrite(writes_zero(after_tag(n),n.next,12,State(disabled()),flags_were_zero(n)),
        rewrite(reads_number(headed(n),Global(18),0,nonneg(0),no_debug),
        rewrite(published,
        rewrite(reads_ptr(headed(n),Global(19),0,Null(),no_retired),
        rewrite(reads_number(headed(n),Global(16),0,nonneg(0),no_log),Refl()))))))))))))


def header_count(n: Memory) -> Eq[cell(headed(n),At(n.next,0),0),Count(nonneg(1))]:
    return trans(put_away(after_tag(n),n.next,12,State(disabled()),n.next,0,Refl()),
                 trans(put_away(after_count(n),n.next,8,Count(nonneg(9)),n.next,0,Refl()),
                       put_here(blank(n,96),n.next,0,Count(nonneg(1)))))


def header_tag(n: Memory) -> Eq[cell(headed(n),At(n.next,0),8),Count(nonneg(9))]:
    return trans(put_away(after_tag(n),n.next,12,State(disabled()),n.next,8,Refl()),
                 put_here(after_count(n),n.next,8,Count(nonneg(9))))


def header_flags(n: Memory) -> Eq[cell(headed(n),At(n.next,0),12),State(disabled())]:
    return put_here(after_tag(n),n.next,12,State(disabled()))


def body_word(n: Memory, o: Nat, fits: Eq[o+8<=96,True],
              apart_count: Eq[same_ptr(At(n.next,o),At(n.next,0)),False],
              apart_tag: Eq[same_ptr(At(n.next,o),At(n.next,8)),False],
              apart_flags: Eq[same_ptr(At(n.next,o),At(n.next,12)),False]) -> Eq[
                  cell(headed(n),At(n.next,o),0),Zero()]:
    return trans(put_away(after_tag(n),n.next,12,State(disabled()),n.next,o,apart_flags),
                 trans(put_away(after_count(n),n.next,8,Count(nonneg(9)),n.next,o,apart_tag),
                       trans(put_away(blank(n,96),n.next,0,Count(nonneg(1)),n.next,o,apart_count),
                             blank_word(n,96,o,fits))))


def body_null(n: Memory, o: Nat, fits: Eq[o+8<=96,True],
              apart_count: Eq[same_ptr(At(n.next,o),At(n.next,0)),False],
              apart_tag: Eq[same_ptr(At(n.next,o),At(n.next,8)),False],
              apart_flags: Eq[same_ptr(At(n.next,o),At(n.next,12)),False]) -> Eq[
                  load_ptr(headed(n),At(n.next,o),0),Done(headed(n),Null())]:
    return cong(lambda c: as_ptr(headed(n),c),body_word(n,o,fits,apart_count,apart_tag,apart_flags))


class FreshSlots[m: Memory, owner: Nat, slots: List[Slot]](Data):
    """Every enumerated role-one field is within the 96-byte object and null."""
    pass


@dataclass(frozen=True)
class FreshEnd[m: Memory, owner: Nat](FreshSlots[m,owner,Nil()]):
    pass


@dataclass(frozen=True)
class FreshField[m: Memory, owner: Nat, offset: Nat, rest: List[Slot]](
    FreshSlots[m,owner,Cons(Field(At(owner,offset),nonneg(1)),rest)]
):
    in_body: Eq[16<=offset,True]
    fits: Eq[offset+8<=96,True]
    empty: Eq[load_ptr(m,At(owner,offset),0),Done(m,Null())]
    more: FreshSlots[m,owner,rest]


def five_slots(n: Memory) -> FreshSlots[headed(n),n.next,owned_fields(n.next,func_expected_ownership())]:
    return FreshField(Refl(),Refl(),body_null(n,24,Refl(),Refl(),Refl(),Refl()),
           FreshField(Refl(),Refl(),body_null(n,32,Refl(),Refl(),Refl(),Refl()),
           FreshField(Refl(),Refl(),body_null(n,64,Refl(),Refl(),Refl(),Refl()),
           FreshField(Refl(),Refl(),body_null(n,80,Refl(),Refl(),Refl(),Refl()),
           FreshField(Refl(),Refl(),body_null(n,88,Refl(),Refl(),Refl(),Refl()),FreshEnd())))))


def actual_visitor_contract(owner: Nat) -> Eq[func_whole(owner),owned_fields(owner,func_expected_ownership())]:
    return trans(func_whole_contract(owner),
                 trans(func_fixed_contract(owner),
                       cong(lambda offsets: owned_fields(owner,offsets),func_release_contract())))


def actual_visitor_empty(n: Memory) -> FreshSlots[headed(n),n.next,func_whole(n.next)]:
    return subst(lambda fields: FreshSlots[headed(n),n.next,fields],
                 sym(actual_visitor_contract(n.next)),five_slots(n))


def one_count(n: Memory, heap: Heap, none: Eq[heap.counts(n.next),0]) -> Eq[
    perform(heap,Allocate(n.next)).counts(n.next),1]:
    return rewrite(nat_eq_refl(n.next),rewrite(none,Refl()))


def one_owner(n: Memory, heap: Heap, none: Eq[heap.owners(n.next),0]) -> Eq[
    perform(heap,Allocate(n.next)).owners(n.next),1]:
    return rewrite(nat_eq_refl(n.next),rewrite(none,Refl()))


def initially_live(n: Memory, heap: Heap) -> Eq[perform(heap,Allocate(n.next)).live(n.next),True]:
    return rewrite(nat_eq_refl(n.next),Refl())


def header_agrees(n: Memory, heap: Heap, none: Eq[heap.counts(n.next),0]) -> Eq[
    cell(headed(n),At(n.next,0),0),Count(nonneg(perform(heap,Allocate(n.next)).counts(n.next)))]:
    return rewrite(one_count(n,heap,none),header_count(n))


def heap_allocation_bridge(n: Memory, heap: Heap, sound: Sound[heap],
                           fresh: Eq[heap.live(n.next),False],
                           no_count: Eq[heap.counts(n.next),0],
                           no_owner: Eq[heap.owners(n.next),0]) -> And[
    Sound[perform(heap,Allocate(n.next))],
    And[Eq[perform(heap,Allocate(n.next)).live(n.next),True],
        And[Eq[perform(heap,Allocate(n.next)).owners(n.next),1],
            And[Eq[cell(headed(n),At(n.next,0),0),Count(nonneg(perform(heap,Allocate(n.next)).counts(n.next)))],
                FreshSlots[headed(n),n.next,func_whole(n.next)]]]]
]:
    # fresh is the existing abstract Allowed(Allocate) precondition;
    # neither physical allocator freshness nor the correspondence to the
    # entire concrete heap is inferred from a numeric address alone.
    return Both(allocate_good(heap,n.next,sound),
           Both(initially_live(n,heap),
           Both(one_owner(n,heap,no_owner),
           Both(header_agrees(n,heap,no_count),actual_visitor_empty(n)))))


def allocates_sound(w: World, h: Host, m: Memory, n: Memory, heap: Heap,
                    gate_result: Eq[h.gate(m),n],
                    room: Eq[w.room(n.next),True],
                    no_log: Eq[n.globals(16),Count(nonneg(0))],
                    frozen: Eq[n.globals(17),Count(nonneg(1))],
                    no_debug: Eq[n.globals(18),Count(nonneg(0))],
                    no_retired: Eq[n.globals(19),Link(Null())],
                    published: Eq[h.publish(At(n.next,0)),nonneg(1)],
                    sound: Sound[heap], fresh: Eq[heap.live(n.next),False],
                    no_count: Eq[heap.counts(n.next),0],
                    no_owner: Eq[heap.owners(n.next),0]) -> And[
    Eq[ordinary_func_alloc(w,h,m),Done(headed(n),At(n.next,0))],
    And[Sound[perform(heap,Allocate(n.next))],
        And[Eq[perform(heap,Allocate(n.next)).live(n.next),True],
            And[Eq[perform(heap,Allocate(n.next)).owners(n.next),1],
                And[Eq[cell(headed(n),At(n.next,0),0),Count(nonneg(perform(heap,Allocate(n.next)).counts(n.next)))],
                    FreshSlots[headed(n),n.next,func_whole(n.next)]]]]]
]:
    return Both(allocates(w,h,m,n,gate_result,room,no_log,frozen,no_debug,no_retired,published),
                heap_allocation_bridge(n,heap,sound,fresh,no_count,no_owner))
