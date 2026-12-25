"""Counted heap ownership agrees with actual ordinary FUNC prefix.

Only the selected valid private supplied-capture prefix, not full return,
tracking or collection. The old Sound heap and original fresh/model/count
premises remain explicit. No assumed reached memory, no trusted imported
certificate. SourceReachedWords and SourceFields carry the exact reached
source execution; actual_source_fields constructs them under the original premises.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_fresh_memory import Fresh
from pcc.proof.collector_refinement import or_right
from pcc.proof.fixed_func_alloc import headed, header_tag, initially_live, one_count, one_owner
from pcc.proof.func_alloc_handoff import new_heap, other_block_word
from pcc.proof.func_capture import CapturePublication, captured, ordinary_capture_publication
from pcc.proof.func_capture_neutral_adapter import tuple_apart
from pcc.proof.func_capture_prefix_model import InitDone, PrefixDone, RoleValues, exact_model_word, finish_words
from pcc.proof.func_capture_reached_source import SourceFields, actual_source_fields, plan_not_written, tuple_reverse_apart
from pcc.proof.func_capture_source import func_initial_words
from pcc.proof.func_capture_words import PointerWord
from pcc.proof.heap_safety import Heap, Link as HeapLink, Sound, allocate_good, perform
from pcc.proof.memory import At, Cell, Count, Link, Memory, Null, Ptr, State, World, cell, is_null
from pcc.proof.prelude import Eq, List, Refl, cong, sym, trans
from pcc.proof.root_transfer import disabled
from pcc.proof.runtime import Data, Nat, nonneg, rewrite


def tuple_count_after_alloc(n: Memory,heap: Heap,tuple_: Nat,fresh: Fresh(n),
                            header: Eq[n.heap(tuple_)(0),Count(nonneg(heap.counts(tuple_)))]) -> Eq[
    new_heap(n,heap).counts(tuple_),heap.counts(tuple_)]:
    return rewrite(tuple_reverse_apart(n,fresh,tuple_,heap.counts(tuple_),header),Refl())


def tuple_owner_after_alloc(n: Memory,heap: Heap,tuple_: Nat,fresh: Fresh(n),
                           header: Eq[n.heap(tuple_)(0),Count(nonneg(heap.counts(tuple_)))]) -> Eq[
    new_heap(n,heap).owners(tuple_),heap.owners(tuple_)]:
    return rewrite(tuple_reverse_apart(n,fresh,tuple_,heap.counts(tuple_),header),Refl())


def allocated_capture_heap(n: Memory,heap: Heap,tuple_: Nat) -> Heap:
    return perform(new_heap(n,heap),HeapLink(n.next,tuple_))


def initialized_existing_word(w: World,n: Memory,tuple_: Nat,words: List[PointerWord],b: Nat,o: Nat,value: Cell,
                              init: InitDone[w,headed(n),n.next,tuple_,words],
                              apart: Eq[b==n.next,False],old: Eq[n.heap(b)(o),value]) -> Eq[
    cell(init.post,At(b,o),0),value]:
    return trans(init.other_same(b)(o)(apart),trans(other_block_word(n,b,o,apart),old))


def publication_from_prefix(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,
                            words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
                            reached: PrefixDone[w,headed(n),n.next,tuple_,words,heap.counts(tuple_)],
                            fresh: Fresh(n),old_sound: Sound[heap],old_tuple_live: Eq[heap.live(tuple_),True],
                            caller_owned: Eq[1<=heap.owners(tuple_),True],
                            initialized: Eq[n.globals(20),Count(nonneg(1))],
                            selected: Eq[n.globals(21),Count(nonneg(0))],
                            atomic_on: Eq[n.globals(22),Count(nonneg(1))],
                            no_log: Eq[n.globals(16),Count(nonneg(0))],
                            tag: Eq[n.heap(tuple_)(8),Count(nonneg(7))],
                            flags: Eq[n.heap(tuple_)(12),State(disabled())],
                            header: Eq[n.heap(tuple_)(0),Count(nonneg(heap.counts(tuple_)))],
                            positive: Eq[0<heap.counts(tuple_),True],
                            fits: Eq[nonneg(heap.counts(tuple_))+nonneg(1)<=nonneg(9223372036854775807),True]) -> CapturePublication[
    w,reached.initial.post,new_heap(n,heap),n.next,tuple_]:
    # Derive the actual pre-store premises at the named reached initialization
    # memory, not a caller-provided valid store state or arbitrary post memory.
    # Allocate gives Sound + owner live; old tuple is distinct and still live.
    return ordinary_capture_publication(w,reached.initial.post,new_heap(n,heap),n.next,tuple_,
        allocate_good(heap,n.next,old_sound),initially_live(n,heap),or_right(n.next==tuple_,heap.live(tuple_),old_tuple_live),
        tuple_reverse_apart(n,fresh,tuple_,heap.counts(tuple_),header),
        trans(reached.initial.unwritten(8)(plan_not_written(entry,name,words,plan,8,Refl()))(Refl()),header_tag(n)),
        trans(cong(lambda c: 1<=c,tuple_owner_after_alloc(n,heap,tuple_,fresh,header)),caller_owned),
        trans(reached.initial.globals_same(20),initialized),trans(reached.initial.globals_same(21),selected),
        trans(reached.initial.globals_same(22),atomic_on),trans(reached.initial.globals_same(16),no_log),
        initialized_existing_word(w,n,tuple_,words,tuple_,8,Count(nonneg(7)),reached.initial,
            tuple_apart(n,fresh,tuple_,heap.counts(tuple_),header),tag),
        initialized_existing_word(w,n,tuple_,words,tuple_,12,State(disabled()),reached.initial,
            tuple_apart(n,fresh,tuple_,heap.counts(tuple_),header),flags),
        trans(initialized_existing_word(w,n,tuple_,words,tuple_,0,Count(nonneg(heap.counts(tuple_))),reached.initial,
                  tuple_apart(n,fresh,tuple_,heap.counts(tuple_),header),header),
              cong(lambda c: Count(nonneg(c)),sym(tuple_count_after_alloc(n,heap,tuple_,fresh,header)))),
        trans(cong(lambda c: 0<c,tuple_count_after_alloc(n,heap,tuple_,fresh,header)),positive),
        trans(cong(lambda c: nonneg(c)+nonneg(1)<=nonneg(9223372036854775807),
                   tuple_count_after_alloc(n,heap,tuple_,fresh,header)),fits),reached.initial.empty64)


def align_prefix_to_model(w: World,n: Memory,tuple_: Nat,heap: Heap,words: List[PointerWord],
                          reached: PrefixDone[w,headed(n),n.next,tuple_,words,heap.counts(tuple_)],
                          fresh: Fresh(n),header: Eq[n.heap(tuple_)(0),Count(nonneg(heap.counts(tuple_)))]) -> Eq[
    reached.post,captured(reached.initial.post,n.next,tuple_,new_heap(n,heap).counts(tuple_))]:
    return trans(reached.model,cong(lambda c: captured(reached.initial.post,n.next,tuple_,c),
                 sym(tuple_count_after_alloc(n,heap,tuple_,fresh,header))))


def allocated_capture_model_count(n: Memory,heap: Heap,tuple_: Nat,
                                  no_count: Eq[heap.counts(n.next),0],apart: Eq[tuple_==n.next,False]) -> Eq[
    allocated_capture_heap(n,heap,tuple_).counts(n.next),1]:
    # The added counted edge targets the already distinct tuple, not the
    # function's fresh owner identity.
    return rewrite(apart,one_count(n,heap,no_count))


class PrefixOwnershipWords[w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord]](Data):
    pass


@dataclass(frozen=True)
class OwnedPrefixWords[w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord]](
    PrefixOwnershipWords[w,h,m,n,entry,tuple_,name,heap,words]
):
    fields: SourceFields[w,h,m,n,entry,tuple_,name,heap.counts(tuple_),words]
    publication: CapturePublication[w,fields.source.reached.initial.post,new_heap(n,heap),n.next,tuple_]
    actual_model: Eq[fields.source.reached.post,captured(fields.source.reached.initial.post,n.next,tuple_,new_heap(n,heap).counts(tuple_))]
    actual_count: Eq[cell(fields.source.reached.post,At(tuple_,0),0),Count(nonneg(allocated_capture_heap(n,heap,tuple_).counts(tuple_)))]
    function_owner: Eq[allocated_capture_heap(n,heap,tuple_).owners(n.next),1]
    function_model_count: Eq[allocated_capture_heap(n,heap,tuple_).counts(n.next),1]
    function_actual_count: Eq[cell(fields.source.reached.post,At(n.next,0),0),Count(nonneg(allocated_capture_heap(n,heap,tuple_).counts(n.next)))]
    caller_still_owned: Eq[1<=allocated_capture_heap(n,heap,tuple_).owners(tuple_),True]
    sound: Sound[allocated_capture_heap(n,heap,tuple_)]
    role_words: RoleValues(fields.source.reached.post,n.next,tuple_)


def pack_prefix_ownership(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord],
                          fields: SourceFields[w,h,m,n,entry,tuple_,name,heap.counts(tuple_),words],
                          local: CapturePublication[w,fields.source.reached.initial.post,new_heap(n,heap),n.next,tuple_],
                          aligned: Eq[fields.source.reached.post,captured(fields.source.reached.initial.post,n.next,tuple_,new_heap(n,heap).counts(tuple_))],
                          no_owner: Eq[heap.owners(n.next),0],no_count: Eq[heap.counts(n.next),0],apart: Eq[tuple_==n.next,False]) -> PrefixOwnershipWords[w,h,m,n,entry,tuple_,name,heap,words]:
    # Connect the actual source post-counts to Allocate then Link. The
    # one caller owner is retained; the new capture is an edge, not a
    # second external/caller owner. The local publication also carries
    # exact added_edge, visitor_field and per-owner unchanged proofs.
    return OwnedPrefixWords(fields,local,aligned,
        trans(cong(lambda p: cell(p,At(tuple_,0),0),aligned),local.model_count),
        trans(local.owners_unchanged(n.next),one_owner(n,heap,no_owner)),
        allocated_capture_model_count(n,heap,tuple_,no_count,apart),
        trans(fields.function_header,
              cong(lambda c: Count(nonneg(c)),sym(allocated_capture_model_count(n,heap,tuple_,no_count,apart)))),
        local.caller_still_owned,local.model_sound,fields.roles)


def ownership_from_fields(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord],
                          fields: SourceFields[w,h,m,n,entry,tuple_,name,heap.counts(tuple_),words],
                          fresh: Fresh(n),old_sound: Sound[heap],old_tuple_live: Eq[heap.live(tuple_),True],
                          new: Eq[heap.live(n.next),False],no_owner: Eq[heap.owners(n.next),0],no_count: Eq[heap.counts(n.next),0],
                          caller_owned: Eq[1<=heap.owners(tuple_),True],
                          initialized: Eq[n.globals(20),Count(nonneg(1))],
                          selected: Eq[n.globals(21),Count(nonneg(0))],
                          atomic_on: Eq[n.globals(22),Count(nonneg(1))],
                          no_log: Eq[n.globals(16),Count(nonneg(0))],
                          tag: Eq[n.heap(tuple_)(8),Count(nonneg(7))],
                          flags: Eq[n.heap(tuple_)(12),State(disabled())],
                          header: Eq[n.heap(tuple_)(0),Count(nonneg(heap.counts(tuple_)))],
                          positive: Eq[0<heap.counts(tuple_),True],
                          fits: Eq[nonneg(heap.counts(tuple_))+nonneg(1)<=nonneg(9223372036854775807),True]) -> PrefixOwnershipWords[w,h,m,n,entry,tuple_,name,heap,words]:
    # All original explicit old-heap, freshness and count assumptions remain.
    # The source witness contains its actual run and exact generated plan;
    # no actual post-state relation is merely assumed by the top-level builder.
    return pack_prefix_ownership(w,h,m,n,entry,tuple_,name,heap,words,fields,
        publication_from_prefix(w,n,entry,tuple_,name,heap,words,fields.source.plan,fields.source.reached,
            fresh,old_sound,old_tuple_live,caller_owned,initialized,selected,atomic_on,no_log,tag,flags,header,positive,fits),
        align_prefix_to_model(w,n,tuple_,heap,words,fields.source.reached,fresh,header),
        no_owner,no_count,tuple_apart(n,fresh,tuple_,heap.counts(tuple_),header))


def actual_prefix_ownership(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,
                            entry_present: Eq[is_null(entry),False],
                            gate_result: Eq[h.gate(m),n],
                            room: Eq[w.room(n.next),True],
                            no_log: Eq[n.globals(16),Count(nonneg(0))],
                            frozen: Eq[n.globals(17),Count(nonneg(1))],
                            no_debug: Eq[n.globals(18),Count(nonneg(0))],
                            no_retired: Eq[n.globals(19),Link(Null())],
                            initialized: Eq[n.globals(20),Count(nonneg(1))],
                            selected: Eq[n.globals(21),Count(nonneg(0))],
                            atomic_on: Eq[n.globals(22),Count(nonneg(1))],
                            published: Eq[h.publish(At(n.next,0)),nonneg(1)],
                            fresh: Fresh(n),
                            tag: Eq[n.heap(tuple_)(8),Count(nonneg(7))],
                            flags: Eq[n.heap(tuple_)(12),State(disabled())],
                            header: Eq[n.heap(tuple_)(0),Count(nonneg(heap.counts(tuple_)))],
                            positive: Eq[0<heap.counts(tuple_),True],
                            fits: Eq[nonneg(heap.counts(tuple_))+nonneg(1)<=nonneg(9223372036854775807),True],
                            old_sound: Sound[heap],old_tuple_live: Eq[heap.live(tuple_),True],
                            new: Eq[heap.live(n.next),False],no_owner: Eq[heap.owners(n.next),0],no_count: Eq[heap.counts(n.next),0],
                            caller_owned: Eq[1<=heap.owners(tuple_),True],
                            words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)]) -> PrefixOwnershipWords[w,h,m,n,entry,tuple_,name,heap,words]:
    # Exact original source premises with count instantiated by old heap
    # count, plus all original model assumptions; actual reached prefix
    # and observations are constructed, never supplied as assumptions.
    return ownership_from_fields(w,h,m,n,entry,tuple_,name,heap,words,
        actual_source_fields(w,h,m,n,entry,tuple_,name,heap.counts(tuple_),
            entry_present,gate_result,room,no_log,frozen,no_debug,no_retired,initialized,selected,atomic_on,
            published,fresh,tag,flags,header,positive,fits,words,plan),
        fresh,old_sound,old_tuple_live,new,no_owner,no_count,caller_owned,
        initialized,selected,atomic_on,no_log,tag,flags,header,positive,fits)


def allocation_capture_count_agrees_words(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,
                                           words: List[PointerWord],owned: PrefixOwnershipWords[w,h,m,n,entry,tuple_,name,heap,words]) -> Eq[
    cell(captured(finish_words(headed(n),n.next,words),n.next,tuple_,heap.counts(tuple_)),At(tuple_,0),0),
    Count(nonneg(allocated_capture_heap(n,heap,tuple_).counts(tuple_))) ]:
    return exact_model_word(w,headed(n),n.next,tuple_,words,heap.counts(tuple_),owned.fields.source.reached,
        tuple_,0,Count(nonneg(allocated_capture_heap(n,heap,tuple_).counts(tuple_))),owned.actual_count)
