"""The real ordinary fresh FUNC allocation followed by counted root handoff.

Both source projections are already checked independently. The allocator's
post-safepoint memory n has logical Fresh, a valid pre-registered empty
private slot, stable initialized GC0 controls and a successful payload-
preserving private cell publication. No caller ownership may be copied
while moving the sole incoming token to that slot.

The proof derives the real sequential result, preservation of old words,
the exact counted owner relation and unchanged initialized object words.
It does not infer physical allocator provenance from the logical block
number, or claim the compiler has registered every root. The fresh FUNC
is not yet a completed callable and is untracked here: the constructor's
field/capture writes and successful tracking are a separate obligation
before the collector's covering mark theorem can apply to it.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collection import tally
from pcc.proof.collector_boolean import and_right_false
from pcc.proof.collector_counted_alloc import blank, not_below_itself
from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_fresh_memory import Fresh, in_use
from pcc.proof.collector_refinement import differ, otherwise, poked_other
from pcc.proof.fixed_func_alloc import (
    FreshSlots, actual_visitor_empty, after_count, after_tag, allocates,
    headed, header_agrees, initially_live, one_owner,
)
from pcc.proof.fixed_func_alloc_source import ordinary_func_alloc
from pcc.proof.fixed_owner_slots_source import func_whole
from pcc.proof.heap_safety import Allocate, Heap, Sound, allocate_good, perform
from pcc.proof.memory import At, Cell, Count, Done, Link, Memory, Null, Ptr, State, World, bind, cell, is_gone, same_ptr
from pcc.proof.prelude import And, Both, Eq, Refl, Tt, sym, trans
from pcc.proof.root_handoff import handed, handoff_result, header_preserved, other_word, owners_preserved
from pcc.proof.root_handoff_source import pcc_gc_store_root_take
from pcc.proof.root_transfer import disabled, slot_count
from pcc.proof.runtime import Bool, Nat, Pi, nonneg, rewrite


def committed(n: Memory,b: Nat,o: Nat) -> Memory:
    return handed(headed(n),b,o,n.next)


def new_heap(n: Memory,heap: Heap) -> Heap:
    return perform(heap,Allocate(n.next))


def other_block_word(n: Memory,b: Nat,o: Nat,apart: Eq[b==n.next,False]) -> Eq[
    headed(n).heap(b)(o),n.heap(b)(o)]:
    # The actual selected allocation poststate only carves/clears its new
    # block and installs the three header words. Reuse existing word lemmas.
    return trans(poked_other(after_tag(n),n.next,12,State(disabled()),b,o,apart),
           trans(poked_other(after_count(n),n.next,8,Count(nonneg(9)),b,o,apart),
           trans(poked_other(blank(n,96),n.next,0,Count(nonneg(1)),b,o,apart),
                 otherwise(apart,otherwise(apart,Refl())))))


def old_link_below(n: Memory,fresh: Fresh(n),b: Nat,o: Nat,q: Ptr,
                   word: Eq[n.heap(b)(o),Link(q)]) -> Eq[b<n.next,True]:
    # A live Link cell cannot be a Gone word in the model's fresh suffix.
    return in_use(n,fresh,b,o,rewrite(word,Refl()))


def old_link_apart(n: Memory,fresh: Fresh(n),b: Nat,o: Nat,q: Ptr,
                   word: Eq[n.heap(b)(o),Link(q)]) -> Eq[b==n.next,False]:
    return differ(b,n.next,lambda e: not_below_itself(b,n.next,old_link_below(n,fresh,b,o,q,word),e))


def old_link(n: Memory,fresh: Fresh(n),b: Nat,o: Nat,q: Ptr,
             word: Eq[n.heap(b)(o),Link(q)]) -> Eq[headed(n).heap(b)(o),Link(q)]:
    return trans(other_block_word(n,b,o,old_link_apart(n,fresh,b,o,q,word)),word)


def owner_word_apart(n: Memory,fresh: Fresh(n),b: Nat,o: Nat,p: Nat,
                     empty: Eq[n.heap(b)(o),Link(Null())]) -> Eq[same_ptr(At(n.next,p),At(b,o)),False]:
    return and_right_false(p==o,n.next==b,
        differ(n.next,b,lambda e: not_below_itself(b,n.next,old_link_below(n,fresh,b,o,Null(),empty),sym(e))))


def object_word_kept(n: Memory,fresh: Fresh(n),b: Nat,o: Nat,p: Nat,
                     empty: Eq[n.heap(b)(o),Link(Null())]) -> Eq[
    cell(committed(n,b,o),At(n.next,p),0),cell(headed(n),At(n.next,p),0)]:
    return other_word(headed(n),b,o,n.next,n.next,p,owner_word_apart(n,fresh,b,o,p,empty))


def tally_token(hit: Bool,n: Nat) -> Eq[tally(hit,n),n+tally(hit,0)]:
    match hit:
        case True:
            return Refl()
        case False:
            return Refl()


def new_owner_token(n: Memory,fresh: Fresh(n),heap: Heap,b: Nat,o: Nat,x: Nat,
                    empty: Eq[n.heap(b)(o),Link(Null())]) -> Eq[
    new_heap(n,heap).owners(x),heap.owners(x)+slot_count(Link(At(n.next,0)),cell(headed(n),At(b,o),0),x)]:
    # Allocate raises exactly the count for this logical owner. The incoming
    # reference therefore accounts for that increment, with the old owners
    # and the empty destination accounted for separately.
    return rewrite(old_link(n,fresh,b,o,Null(),empty),tally_token(n.next==x,heap.owners(x)))


def owner_location_after(n: Memory,fresh: Fresh(n),heap: Heap,b: Nat,o: Nat,x: Nat,
                         empty: Eq[n.heap(b)(o),Link(Null())]) -> Eq[
    new_heap(n,heap).owners(x),heap.owners(x)+slot_count(Link(Null()),cell(committed(n,b,o),At(b,o),0),x)]:
    return owners_preserved(new_heap(n,heap),headed(n),b,o,n.next,x,heap.owners(x),
                            old_link(n,fresh,b,o,Null(),empty),new_owner_token(n,fresh,heap,b,o,x,empty))


def header_after_handoff(n: Memory,fresh: Fresh(n),heap: Heap,b: Nat,o: Nat,
                        empty: Eq[n.heap(b)(o),Link(Null())],
                        no_count: Eq[heap.counts(n.next),0]) -> Eq[
    cell(committed(n,b,o),At(n.next,0),0),Count(nonneg(new_heap(n,heap).counts(n.next)))]:
    return header_preserved(new_heap(n,heap),headed(n),b,o,n.next,
                            owner_word_apart(n,fresh,b,o,0,empty),header_agrees(n,heap,no_count))


def alloc_then_handoff(w: World,h: Host,m: Memory,n: Memory,b: Nat,o: Nat,
                       gate_result: Eq[h.gate(m),n],
                       room: Eq[w.room(n.next),True],
                       no_log: Eq[n.globals(16),Count(nonneg(0))],
                       frozen: Eq[n.globals(17),Count(nonneg(1))],
                       no_debug: Eq[n.globals(18),Count(nonneg(0))],
                       no_retired: Eq[n.globals(19),Link(Null())],
                       initialized: Eq[n.globals(20),Count(nonneg(1))],
                       selected: Eq[n.globals(21),Count(nonneg(0))],
                       published: Eq[h.publish(At(n.next,0)),nonneg(1)],
                       fresh: Fresh(n),empty: Eq[n.heap(b)(o),Link(Null())]) -> Eq[
    bind(ordinary_func_alloc(w,h,m),lambda m: lambda obj: pcc_gc_store_root_take(w,m,At(b,o),obj)),
    Done(committed(n,b,o),Tt())]:
    return rewrite(allocates(w,h,m,n,gate_result,room,no_log,frozen,no_debug,no_retired,published),
        rewrite(handoff_result(w,headed(n),b,o,n.next,initialized,selected,no_log,
                              old_link(n,fresh,b,o,Null(),empty)),Refl()))


def allocation_handoff_heap(n: Memory,heap: Heap,b: Nat,o: Nat,
                             fresh: Fresh(n),empty: Eq[n.heap(b)(o),Link(Null())],
                             old_sound: Sound[heap],new: Eq[heap.live(n.next),False],
                             no_count: Eq[heap.counts(n.next),0],no_owner: Eq[heap.owners(n.next),0]) -> And[
    Sound[new_heap(n,heap)],
    And[Eq[new_heap(n,heap).live(n.next),True],
        And[Eq[new_heap(n,heap).owners(n.next),1],
            Eq[cell(committed(n,b,o),At(n.next,0),0),Count(nonneg(new_heap(n,heap).counts(n.next)))]]]
]:
    # Independently establish the heap/count postcondition of the actual
    # sequential result. The model's Allowed fresh-object premise remains
    # explicit, and the count starts at zero before this allocation.
    return Both(allocate_good(heap,n.next,old_sound),
                Both(initially_live(n,heap),Both(one_owner(n,heap,no_owner),
                    header_after_handoff(n,fresh,heap,b,o,empty,no_count))))


def allocation_handoff_locations(n: Memory,heap: Heap,b: Nat,o: Nat,
                                  fresh: Fresh(n),empty: Eq[n.heap(b)(o),Link(Null())]) -> Pi[
    Nat,lambda x: Eq[new_heap(n,heap).owners(x),
        heap.owners(x)+slot_count(Link(Null()),cell(committed(n,b,o),At(b,o),0),x)]
]:
    return lambda x: owner_location_after(n,fresh,heap,b,o,x,empty)


def allocation_handoff_words(n: Memory,b: Nat,o: Nat,
                              fresh: Fresh(n),empty: Eq[n.heap(b)(o),Link(Null())]) -> And[
    FreshSlots[headed(n),n.next,func_whole(n.next)],
    Pi[Nat,lambda p: Eq[cell(committed(n,b,o),At(n.next,p),0),cell(headed(n),At(n.next,p),0)]]
]:
    # Fresh visitor slots and every object word are unchanged by transfer;
    # no assertion of track state or collector disposition is made.
    return Both(actual_visitor_empty(n),lambda p: object_word_kept(n,fresh,b,o,p,empty))
