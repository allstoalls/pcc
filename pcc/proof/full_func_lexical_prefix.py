"""Ordinary full numeric lexical prefix refinement, before tracking.

Both source executions retain their exact actual reached state and local
cut. The full initialized header value and its relation to the semantic
view are derived from the published ordinary allocator and actual same
initialization and retaining stores. Only the original supported
supplied-capture path is modeled. No whole tracking, local Heap ownership
composition, census, reclamation or concurrency result is asserted here.
"""

from __future__ import annotations
from dataclasses import dataclass

from pcc.proof.collector_boolean import and_right_false
from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_fresh_memory import Fresh
from pcc.proof.collector_refinement import step
from pcc.proof.fixed_func_alloc import body_word, headed
from pcc.proof.full_func_header_alloc import FullAllocationPair, HeaderPair, actual_full_allocation_pair, full_headed, projection_zero
from pcc.proof.full_func_header_alloc_source import full_flags_offset
from pcc.proof.full_func_lexical_prefix_source import actual_full_lexical_prefix
from pcc.proof.full_header_prefix_frames import paired_empty_words, pair_reached_prefix
from pcc.proof.func_alloc_handoff import other_block_word
from pcc.proof.func_capture_neutral_adapter import actual_prefix_words, exact_plan_distinct, exact_plan_empty, exact_plan_without64, tuple_apart
from pcc.proof.func_capture_prefix_model import InitDone, PrefixDone, finish_words, valid_prefix_witness, zero_after_words
from pcc.proof.func_capture_reached_source import SourceReachedWords, join_source_reached, plan_not_written
from pcc.proof.func_capture_source import func_initial_words
from pcc.proof.func_capture_words import EmptyWords, PointerWord, all_writes_result, complete_words, distinct_offsets, includes_offset
from pcc.proof.func_lexical_return import capture_tail_locals_result, lexical_execution
from pcc.proof.func_lexical_return_source import Cut, Locals, actual_capture_locals_prefix, actual_lexical_prefix, capture_locals_given, initialize_locals_given
from pcc.proof.memory import At, Cell, Count, Done, Link, Memory, Null, Ptr, State, World, Zero, cell, is_null
from pcc.proof.prelude import Eq, List, Refl, Tt, cong, sym, trans
from pcc.proof.root_transfer import disabled
from pcc.proof.runtime import Data, Nat, nonneg, rewrite


def plan_without_header(entry: Ptr,name: Ptr,words: List[PointerWord],
                        plan: Eq[words,func_initial_words(entry,name)]) -> Eq[
    includes_offset(words,full_flags_offset()),False]:
    return plan_not_written(entry,name,words,plan,full_flags_offset(),Refl())


def full_plan_empty(n: Memory,entry: Ptr,name: Ptr,words: List[PointerWord],
                    plan: Eq[words,func_initial_words(entry,name)],
                    before: HeaderPair[full_headed(n),headed(n),n.next,0]) -> EmptyWords[full_headed(n),n.next,words]:
    return paired_empty_words(full_headed(n),headed(n),n.next,0,words,before,
        exact_plan_empty(n,entry,name,words,plan),plan_without_header(entry,name,words,plan))


def full_slot64_zero(n: Memory,before: HeaderPair[full_headed(n),headed(n),n.next,0]) -> Eq[
    cell(full_headed(n),At(n.next,64),0),Zero()]:
    return trans(before.other_same(n.next)(64)(Refl()),body_word(n,64,Refl(),Refl(),Refl(),Refl()))


def full_tuple_word(n: Memory,tuple_: Nat,o: Nat,value: Cell,
                    before: HeaderPair[full_headed(n),headed(n),n.next,0],
                    apart: Eq[tuple_==n.next,False],prior: Eq[n.heap(tuple_)(o),value]) -> Eq[
    cell(full_headed(n),At(tuple_,o),0),value]:
    return trans(before.other_same(tuple_)(o)(and_right_false(o==full_flags_offset(),tuple_==n.next,apart)),
        trans(other_block_word(n,tuple_,o,apart),prior))


# Carry the exact proved empty-source premises alongside the actual reached
# state, so the lexical local result uses the *same* ordered initialization.
class FullPrefixWords[w: World,n: Memory,tuple_: Nat,count: Nat,words: List[PointerWord]](Data):
    pass


@dataclass(frozen=True)
class FullPrefixReached[w: World,n: Memory,tuple_: Nat,count: Nat,words: List[PointerWord]](
    FullPrefixWords[w,n,tuple_,count,words]
):
    empty: EmptyWords[full_headed(n),n.next,words]
    unique: Eq[distinct_offsets(words),True]
    no64: Eq[includes_offset(words,64),False]
    zero64: Eq[cell(full_headed(n),At(n.next,64),0),Zero()]
    reached: PrefixDone[w,full_headed(n),n.next,tuple_,words,count]


def full_prefix_from_empty(w: World,n: Memory,tuple_: Nat,count: Nat,words: List[PointerWord],
                           before: HeaderPair[full_headed(n),headed(n),n.next,0],
                           empty: EmptyWords[full_headed(n),n.next,words],
                           unique: Eq[distinct_offsets(words),True],
                           no64: Eq[includes_offset(words,64),False],
                           zero64: Eq[cell(full_headed(n),At(n.next,64),0),Zero()],
                           apart: Eq[tuple_==n.next,False],
                           initialized: Eq[n.globals(20),Count(nonneg(1))],
                           selected: Eq[n.globals(21),Count(nonneg(0))],
                           atomic_on: Eq[n.globals(22),Count(nonneg(1))],
                           no_log: Eq[n.globals(16),Count(nonneg(0))],
                           tag: Eq[n.heap(tuple_)(8),Count(nonneg(7))],
                           flags: Eq[n.heap(tuple_)(12),State(disabled())],
                           header: Eq[n.heap(tuple_)(0),Count(nonneg(count))],
                           positive: Eq[0<count,True],
                           fits: Eq[nonneg(count)+nonneg(1)<=nonneg(9223372036854775807),True]) -> FullPrefixWords[
    w,n,tuple_,count,words]:
    return FullPrefixReached(empty,unique,no64,zero64,
        valid_prefix_witness(w,full_headed(n),n.next,tuple_,words,count,empty,unique,no64,zero64,apart,
            trans(before.globals_same(20),initialized),trans(before.globals_same(21),selected),
            trans(before.globals_same(22),atomic_on),trans(before.globals_same(16),no_log),
            full_tuple_word(n,tuple_,8,Count(nonneg(7)),before,apart,tag),
            full_tuple_word(n,tuple_,12,State(disabled()),before,apart,flags),
            full_tuple_word(n,tuple_,0,Count(nonneg(count)),before,apart,header),positive,fits))


def actual_full_prefix_words(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                             words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
                             before: HeaderPair[full_headed(n),headed(n),n.next,0],
                             fresh: Fresh(n),initialized: Eq[n.globals(20),Count(nonneg(1))],
                             selected: Eq[n.globals(21),Count(nonneg(0))],
                             atomic_on: Eq[n.globals(22),Count(nonneg(1))],
                             no_log: Eq[n.globals(16),Count(nonneg(0))],
                             tag: Eq[n.heap(tuple_)(8),Count(nonneg(7))],
                             flags: Eq[n.heap(tuple_)(12),State(disabled())],
                             header: Eq[n.heap(tuple_)(0),Count(nonneg(count))],
                             positive: Eq[0<count,True],
                             fits: Eq[nonneg(count)+nonneg(1)<=nonneg(9223372036854775807),True]) -> FullPrefixWords[
    w,n,tuple_,count,words]:
    return full_prefix_from_empty(w,n,tuple_,count,words,before,full_plan_empty(n,entry,name,words,plan,before),
        exact_plan_distinct(entry,name,words,plan),exact_plan_without64(entry,name,words,plan),
        full_slot64_zero(n,before),tuple_apart(n,fresh,tuple_,count,header),
        initialized,selected,atomic_on,no_log,tag,flags,header,positive,fits)


def full_initialize_locals(w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],
                           empty: EmptyWords[m,owner,words],unique: Eq[distinct_offsets(words),True],
                           no64: Eq[includes_offset(words,64),False],zero64: Eq[cell(m,At(owner,64),0),Zero()],
                           init: InitDone[w,m,owner,tuple_,words]) -> Eq[
    initialize_locals_given(w,m,At(owner,0),words,At(tuple_,0)),Done(init.post,Locals(At(tuple_,0),nonneg(0)))]:
    # Same checked ordered source initialization and supplied tuple branch
    # as the prior lexical theorem, now at the actual full-word state.
    return trans(step(all_writes_result(m,owner,words,empty,unique),
                    capture_tail_locals_result(w,complete_words(m,owner,words),owner,tuple_,
                        zero_after_words(m,owner,words,64,no64,zero64))),
        cong(lambda p:Done(p,Locals(At(tuple_,0),nonneg(0))),sym(init.model)))


def full_capture_locals_reached(w: World,n: Memory,tuple_: Nat,count: Nat,words: List[PointerWord],
                                full: FullPrefixWords[w,n,tuple_,count,words]) -> Eq[
    capture_locals_given(w,full_headed(n),At(n.next,0),words,At(tuple_,0)),
    Done(full.reached.post,Locals(At(tuple_,0),nonneg(0)))]:
    return step(full_initialize_locals(w,full_headed(n),n.next,tuple_,words,
                    full.empty,full.unique,full.no64,full.zero64,full.reached.initial),
                step(full.reached.retaining,Refl()))


def actual_full_capture_locals_source(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                                       words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
                                       full: FullPrefixWords[w,n,tuple_,count,words]) -> Eq[
    actual_capture_locals_prefix(w,full_headed(n),At(n.next,0),entry,At(tuple_,0),name),
    Done(full.reached.post,Locals(At(tuple_,0),nonneg(0)))]:
    return trans(cong(lambda ws:capture_locals_given(w,full_headed(n),At(n.next,0),ws,At(tuple_,0)),sym(plan)),
        full_capture_locals_reached(w,n,tuple_,count,words,full))


def full_lexical_execution(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                           words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
                           allocation: FullAllocationPair[w,h,m,n],full: FullPrefixWords[w,n,tuple_,count,words],
                           entry_present: Eq[is_null(entry),False]) -> Eq[
    actual_full_lexical_prefix(w,h,m,entry,At(tuple_,0),name),
    Done(full.reached.post,Cut(At(n.next,0),Locals(At(tuple_,0),nonneg(0))))]:
    return rewrite(entry_present,step(allocation.full_execution,
        step(actual_full_capture_locals_source(w,n,entry,tuple_,name,count,words,plan,full),Refl())))


class FullLexicalPair[w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,words: List[PointerWord]](Data):
    pass


@dataclass(frozen=True)
class LexicalPairReached[w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,words: List[PointerWord]](
    FullLexicalPair[w,h,m,n,entry,tuple_,name,count,words]
):
    projected: SourceReachedWords[w,h,m,n,entry,tuple_,name,count,words]
    full: FullPrefixWords[w,n,tuple_,count,words]
    projected_execution: Eq[actual_lexical_prefix(w,h,m,entry,At(tuple_,0),name),
        Done(projected.reached.post,Cut(At(n.next,0),Locals(At(tuple_,0),nonneg(0))))]
    full_execution: Eq[actual_full_lexical_prefix(w,h,m,entry,At(tuple_,0),name),
        Done(full.reached.post,Cut(At(n.next,0),Locals(At(tuple_,0),nonneg(0))))]
    relation: HeaderPair[full.reached.post,projected.reached.post,n.next,0]


def join_full_lexical_pair(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                           words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
                           allocation: FullAllocationPair[w,h,m,n],
                           projected: SourceReachedWords[w,h,m,n,entry,tuple_,name,count,words],
                           full: FullPrefixWords[w,n,tuple_,count,words],
                           entry_present: Eq[is_null(entry),False]) -> FullLexicalPair[w,h,m,n,entry,tuple_,name,count,words]:
    return LexicalPairReached(projected,full,
        lexical_execution(w,h,m,n,entry,tuple_,name,count,words,projected,entry_present),
        full_lexical_execution(w,h,m,n,entry,tuple_,name,count,words,plan,allocation,full,entry_present),
        pair_reached_prefix(w,full_headed(n),headed(n),n.next,tuple_,count,0,words,allocation.relation,
            plan_without_header(entry,name,words,plan),full.reached,projected.reached))


def full_lexical_after_allocation(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                                   words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
                                   allocation: FullAllocationPair[w,h,m,n],entry_present: Eq[is_null(entry),False],
                                   fresh: Fresh(n),initialized: Eq[n.globals(20),Count(nonneg(1))],
                                   selected: Eq[n.globals(21),Count(nonneg(0))],
                                   atomic_on: Eq[n.globals(22),Count(nonneg(1))],
                                   no_log: Eq[n.globals(16),Count(nonneg(0))],
                                   tag: Eq[n.heap(tuple_)(8),Count(nonneg(7))],
                                   flags: Eq[n.heap(tuple_)(12),State(disabled())],
                                   header: Eq[n.heap(tuple_)(0),Count(nonneg(count))],
                                   positive: Eq[0<count,True],
                                   fits: Eq[nonneg(count)+nonneg(1)<=nonneg(9223372036854775807),True]) -> FullLexicalPair[
    w,h,m,n,entry,tuple_,name,count,words]:
    return join_full_lexical_pair(w,h,m,n,entry,tuple_,name,count,words,plan,allocation,
        join_source_reached(w,h,m,n,entry,tuple_,name,count,words,plan,allocation.projected_execution,
            actual_prefix_words(w,n,entry,tuple_,name,count,fresh,initialized,selected,atomic_on,no_log,
                tag,flags,header,positive,fits,words,plan)),
        actual_full_prefix_words(w,n,entry,tuple_,name,count,words,plan,allocation.relation,fresh,
            initialized,selected,atomic_on,no_log,tag,flags,header,positive,fits),entry_present)


def reached_full_word(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                      words: List[PointerWord],pair: FullLexicalPair[w,h,m,n,entry,tuple_,name,count,words]) -> Eq[
    cell(pair.full.reached.post,At(n.next,full_flags_offset()),0),Count(nonneg(0))]:
    return pair.relation.numeric_word


def reached_projected_word(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                           words: List[PointerWord],pair: FullLexicalPair[w,h,m,n,entry,tuple_,name,count,words]) -> Eq[
    cell(pair.projected.reached.post,At(n.next,full_flags_offset()),0),State(disabled())]:
    return trans(pair.relation.semantic_word,cong(lambda flags:State(flags),projection_zero()))


def actual_full_lexical_pair(w: World, h: Host, m: Memory, n: Memory, entry: Ptr, tuple_: Nat, name: Ptr, count: Nat, entry_present: Eq[is_null(entry), False], gate_result: Eq[h.gate(m), n], room: Eq[w.room(n.next), True], no_log: Eq[n.globals(16), Count(nonneg(0))], frozen: Eq[n.globals(17), Count(nonneg(1))], no_debug: Eq[n.globals(18), Count(nonneg(0))], no_retired: Eq[n.globals(19), Link(Null())], initialized: Eq[n.globals(20), Count(nonneg(1))], selected: Eq[n.globals(21), Count(nonneg(0))], atomic_on: Eq[n.globals(22), Count(nonneg(1))], published: Eq[h.publish(At(n.next, 0)), nonneg(1)], fresh: Fresh(n), tag: Eq[n.heap(tuple_)(8), Count(nonneg(7))], flags: Eq[n.heap(tuple_)(12), State(disabled())], header: Eq[n.heap(tuple_)(0), Count(nonneg(count))], positive: Eq[0 < count, True], fits: Eq[nonneg(count) + nonneg(1) <= nonneg(9223372036854775807), True], words: List[PointerWord], plan: Eq[words, func_initial_words(entry, name)]) -> FullLexicalPair[w,h,m,n,entry,tuple_,name,count,words]:
    return full_lexical_after_allocation(w,h,m,n,entry,tuple_,name,count,words,plan,
        actual_full_allocation_pair(w,h,m,n,gate_result,room,no_log,frozen,no_debug,no_retired,published),
        entry_present,fresh,initialized,selected,atomic_on,no_log,tag,flags,header,positive,fits)
