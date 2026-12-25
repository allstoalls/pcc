"""Actual ordinary allocation/capture reaches a named state.

The word list stays neutral with exactly the generated plan equality. The
actual allocation and prefix proofs are existing checked source lemmas,
not assumptions about a post-state. Stop at the supplied capture store,
before self/temporary capture processing, tracking, return or collection.
The exact concrete literal whole-memory corollary remains separate.
It needs its own source-bound checking in a fresh kernel, not a trusted
imported certificate or a replacement by these local observations.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collector_boolean import and_right_false
from pcc.proof.collector_counted_alloc import not_below_itself
from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_fresh_memory import Fresh
from pcc.proof.collector_refinement import differ, step
from pcc.proof.fixed_func_alloc import actual_visitor_contract, allocates, headed, header_count, header_flags, header_tag
from pcc.proof.fixed_owner_slots import func_expected_ownership, owned_fields
from pcc.proof.fixed_owner_slots_source import func_whole
from pcc.proof.fixed_func_alloc_source import ordinary_func_alloc
from pcc.proof.func_capture import captured
from pcc.proof.func_capture_neutral_adapter import actual_prefix_words, actual_source_words, tuple_before_fresh
from pcc.proof.func_capture_prefix_model import InitDone, PrefixDone, RoleValues, exact_model_roles, exact_model_word, finish_words, prefix_model
from pcc.proof.func_capture_source import func_capture_prefix, func_initial_words
from pcc.proof.func_capture_words import PointerWord, includes_offset, value_after_words
from pcc.proof.memory import At, Cell, Count, Done, Link, Memory, Null, Ptr, State, World, bind, cell, is_null, same_ptr
from pcc.proof.prelude import Both, Eq, List, Refl, Tt, cong, sym, trans
from pcc.proof.root_transfer import disabled
from pcc.proof.runtime import Data, Nat, nonneg


class SourceReachedWords[w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,words: List[PointerWord]](Data):
    """Exact ordinary source execution to the named supplied-capture post."""
    pass


@dataclass(frozen=True)
class SourceReached[w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,words: List[PointerWord]](
    SourceReachedWords[w,h,m,n,entry,tuple_,name,count,words]
):
    plan: Eq[words,func_initial_words(entry,name)]
    reached: PrefixDone[w,headed(n),n.next,tuple_,words,count]
    allocation: Eq[ordinary_func_alloc(w,h,m),Done(headed(n),At(n.next,0))]
    source_run: Eq[
        bind(ordinary_func_alloc(w,h,m),
             lambda m: lambda obj: func_capture_prefix(w,m,obj,entry,At(tuple_,0),name)),
        Done(reached.post,Tt())]


def join_source_reached(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                        words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
                        allocation: Eq[ordinary_func_alloc(w,h,m),Done(headed(n),At(n.next,0))],
                        reached: PrefixDone[w,headed(n),n.next,tuple_,words,count]) -> SourceReachedWords[w,h,m,n,entry,tuple_,name,count,words]:
    # Actual source agrees with the exact ordered generic source plan.
    # The actual allocator result joins the actual prefix execution,
    # not an arbitrary intermediate Memory or a pointwise substitute.
    return SourceReached(plan,reached,allocation,
        trans(actual_source_words(w,h,m,entry,tuple_,name,words,plan),
              step(allocation,reached.execution)))


def actual_source_reached(w: World, h: Host, m: Memory, n: Memory, entry: Ptr, tuple_: Nat, name: Ptr, count: Nat, entry_present: Eq[is_null(entry), False], gate_result: Eq[h.gate(m), n], room: Eq[w.room(n.next), True], no_log: Eq[n.globals(16), Count(nonneg(0))], frozen: Eq[n.globals(17), Count(nonneg(1))], no_debug: Eq[n.globals(18), Count(nonneg(0))], no_retired: Eq[n.globals(19), Link(Null())], initialized: Eq[n.globals(20), Count(nonneg(1))], selected: Eq[n.globals(21), Count(nonneg(0))], atomic_on: Eq[n.globals(22), Count(nonneg(1))], published: Eq[h.publish(At(n.next, 0)), nonneg(1)], fresh: Fresh(n), tag: Eq[n.heap(tuple_)(8), Count(nonneg(7))], flags: Eq[n.heap(tuple_)(12), State(disabled())], header: Eq[n.heap(tuple_)(0), Count(nonneg(count))], positive: Eq[0 < count, True], fits: Eq[nonneg(count) + nonneg(1) <= nonneg(9223372036854775807), True], words: List[PointerWord], plan: Eq[words, func_initial_words(entry, name)]) -> SourceReachedWords[w,h,m,n,entry,tuple_,name,count,words]:
    # All original25 premises in exact order and type. entry_present is
    # retained even though this selected cut follows the entry guard.
    return join_source_reached(w,h,m,n,entry,tuple_,name,count,words,plan,
        allocates(w,h,m,n,gate_result,room,no_log,frozen,no_debug,no_retired,published),
        actual_prefix_words(w,n,entry,tuple_,name,count,fresh,initialized,selected,atomic_on,no_log,
                            tag,flags,header,positive,fits,words,plan))


def reached_exact_model(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                        words: List[PointerWord],source: SourceReachedWords[w,h,m,n,entry,tuple_,name,count,words]) -> Eq[
    source.reached.post,captured(finish_words(headed(n),n.next,words),n.next,tuple_,count)]:
    # Whole Memory equality of the reached state; no field-by-field substitute.
    return prefix_model(w,headed(n),n.next,tuple_,words,count,source.reached)


def tuple_reverse_apart(n: Memory,fresh: Fresh(n),tuple_: Nat,count: Nat,
                        header: Eq[n.heap(tuple_)(0),Count(nonneg(count))]) -> Eq[n.next==tuple_,False]:
    return differ(n.next,tuple_,lambda e: not_below_itself(tuple_,n.next,
        tuple_before_fresh(n,fresh,tuple_,count,header),sym(e)))


def plan_value(entry: Ptr,name: Ptr,words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
               offset: Nat,old: Cell,value: Cell,
               actual: Eq[value_after_words(func_initial_words(entry,name),offset,old),value]) -> Eq[
    value_after_words(words,offset,old),value]:
    return trans(cong(lambda ws: value_after_words(ws,offset,old),plan),actual)


def plan_not_written(entry: Ptr,name: Ptr,words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
                     o: Nat,actual: Eq[includes_offset(func_initial_words(entry,name),o),False]) -> Eq[
    includes_offset(words,o),False]:
    return trans(cong(lambda ws: includes_offset(ws,o),plan),actual)


def initialized_null_role(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,words: List[PointerWord],
                          plan: Eq[words,func_initial_words(entry,name)],o: Nat,
                          init: InitDone[w,headed(n),n.next,tuple_,words],
                          apart64: Eq[same_ptr(At(n.next,o),At(n.next,64)),False],
                          wrote_null: Eq[value_after_words(func_initial_words(entry,name),o,cell(headed(n),At(n.next,o),0)),Link(Null())]) -> Eq[
    cell(init.post,At(n.next,o),0),Link(Null())]:
    return trans(init.own_value(o)(apart64),
         plan_value(entry,name,words,plan,o,cell(headed(n),At(n.next,o),0),Link(Null()),wrote_null))


def reached_null_role(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,words: List[PointerWord],
                      plan: Eq[words,func_initial_words(entry,name)],o: Nat,
                      reached: PrefixDone[w,headed(n),n.next,tuple_,words,count],
                      apart64: Eq[same_ptr(At(n.next,o),At(n.next,64)),False],
                      apart_tuple: Eq[same_ptr(At(n.next,o),At(tuple_,0)),False],
                      wrote_null: Eq[value_after_words(func_initial_words(entry,name),o,cell(headed(n),At(n.next,o),0)),Link(Null())]) -> Eq[
    cell(reached.post,At(n.next,o),0),Link(Null())]:
    return trans(reached.other_same(n.next)(o)(apart64)(apart_tuple),
        initialized_null_role(w,n,entry,tuple_,name,words,plan,o,reached.initial,apart64,wrote_null))


def reached_role_one_values(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                            words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
                            reached: PrefixDone[w,headed(n),n.next,tuple_,words,count]) -> RoleValues(
    reached.post,n.next,tuple_):
    # Exact fixed visitor locations 24,32,64,80,88. The four finite source
    # plan checks use the actual words; 64 is the independently derived
    # retaining-store cell. No scalar/borrowed words are new edges.
    return Both(reached_null_role(w,n,entry,tuple_,name,count,words,plan,24,reached,Refl(),Refl(),Refl()),
           Both(reached_null_role(w,n,entry,tuple_,name,count,words,plan,32,reached,Refl(),Refl(),Refl()),
           Both(reached.capture_cell,
           Both(reached_null_role(w,n,entry,tuple_,name,count,words,plan,80,reached,Refl(),Refl(),Refl()),
                reached_null_role(w,n,entry,tuple_,name,count,words,plan,88,reached,Refl(),Refl(),Refl())))))


def retained_header_word(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,words: List[PointerWord],
                         plan: Eq[words,func_initial_words(entry,name)],o: Nat,value: Cell,
                         reached: PrefixDone[w,headed(n),n.next,tuple_,words,count],
                         not_written: Eq[includes_offset(func_initial_words(entry,name),o),False],
                         apart64: Eq[same_ptr(At(n.next,o),At(n.next,64)),False],
                         apart_tuple: Eq[same_ptr(At(n.next,o),At(tuple_,0)),False],
                         old: Eq[cell(headed(n),At(n.next,o),0),value]) -> Eq[
    cell(reached.post,At(n.next,o),0),value]:
    return trans(reached.other_same(n.next)(o)(apart64)(apart_tuple),
        trans(reached.initial.unwritten(o)(plan_not_written(entry,name,words,plan,o,not_written))(apart64),old))


def reached_function_header(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                            words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
                            reached: PrefixDone[w,headed(n),n.next,tuple_,words,count],
                            fresh: Fresh(n),header: Eq[n.heap(tuple_)(0),Count(nonneg(count))]) -> Eq[
    cell(reached.post,At(n.next,0),0),Count(nonneg(1))]:
    return retained_header_word(w,n,entry,tuple_,name,count,words,plan,0,Count(nonneg(1)),reached,
        Refl(),Refl(),and_right_false(0==0,n.next==tuple_,tuple_reverse_apart(n,fresh,tuple_,count,header)),
        header_count(n))


def reached_function_tag(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                         words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
                         reached: PrefixDone[w,headed(n),n.next,tuple_,words,count]) -> Eq[
    cell(reached.post,At(n.next,8),0),Count(nonneg(9))]:
    return retained_header_word(w,n,entry,tuple_,name,count,words,plan,8,Count(nonneg(9)),
        reached,Refl(),Refl(),Refl(),header_tag(n))


def reached_function_flags(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                           words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)],
                           reached: PrefixDone[w,headed(n),n.next,tuple_,words,count]) -> Eq[
    cell(reached.post,At(n.next,12),0),State(disabled())]:
    # Ordinary fresh ctor prefix, still before tracking: flags not promoted.
    return retained_header_word(w,n,entry,tuple_,name,count,words,plan,12,State(disabled()),
        reached,Refl(),Refl(),Refl(),header_flags(n))


class SourceFields[w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,words: List[PointerWord]](Data):
    pass


@dataclass(frozen=True)
class ReachedFields[w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,words: List[PointerWord]](
    SourceFields[w,h,m,n,entry,tuple_,name,count,words]
):
    source: SourceReachedWords[w,h,m,n,entry,tuple_,name,count,words]
    roles: RoleValues(source.reached.post,n.next,tuple_)
    visitor: Eq[func_whole(n.next),owned_fields(n.next,func_expected_ownership())]
    function_header: Eq[cell(source.reached.post,At(n.next,0),0),Count(nonneg(1))]
    function_tag: Eq[cell(source.reached.post,At(n.next,8),0),Count(nonneg(9))]
    function_flags: Eq[cell(source.reached.post,At(n.next,12),0),State(disabled())]
    tuple_header: Eq[cell(source.reached.post,At(tuple_,0),0),Count(nonneg(count)+nonneg(1))]


def fields_from_reached(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                        words: List[PointerWord],source: SourceReachedWords[w,h,m,n,entry,tuple_,name,count,words],
                        fresh: Fresh(n),header: Eq[n.heap(tuple_)(0),Count(nonneg(count))]) -> SourceFields[w,h,m,n,entry,tuple_,name,count,words]:
    return ReachedFields(source,
        reached_role_one_values(w,n,entry,tuple_,name,count,words,source.plan,source.reached),
        actual_visitor_contract(n.next),
        reached_function_header(w,n,entry,tuple_,name,count,words,source.plan,source.reached,fresh,header),
        reached_function_tag(w,n,entry,tuple_,name,count,words,source.plan,source.reached),
        reached_function_flags(w,n,entry,tuple_,name,count,words,source.plan,source.reached),
        source.reached.target_count)


def actual_source_fields(w: World, h: Host, m: Memory, n: Memory, entry: Ptr, tuple_: Nat, name: Ptr, count: Nat, entry_present: Eq[is_null(entry), False], gate_result: Eq[h.gate(m), n], room: Eq[w.room(n.next), True], no_log: Eq[n.globals(16), Count(nonneg(0))], frozen: Eq[n.globals(17), Count(nonneg(1))], no_debug: Eq[n.globals(18), Count(nonneg(0))], no_retired: Eq[n.globals(19), Link(Null())], initialized: Eq[n.globals(20), Count(nonneg(1))], selected: Eq[n.globals(21), Count(nonneg(0))], atomic_on: Eq[n.globals(22), Count(nonneg(1))], published: Eq[h.publish(At(n.next, 0)), nonneg(1)], fresh: Fresh(n), tag: Eq[n.heap(tuple_)(8), Count(nonneg(7))], flags: Eq[n.heap(tuple_)(12), State(disabled())], header: Eq[n.heap(tuple_)(0), Count(nonneg(count))], positive: Eq[0 < count, True], fits: Eq[nonneg(count) + nonneg(1) <= nonneg(9223372036854775807), True], words: List[PointerWord], plan: Eq[words, func_initial_words(entry, name)]) -> SourceFields[w,h,m,n,entry,tuple_,name,count,words]:
    # No caller supplies a post-state or an observed cell proof.
    return fields_from_reached(w,h,m,n,entry,tuple_,name,count,words,
        actual_source_reached(w,h,m,n,entry,tuple_,name,count,entry_present,gate_result,room,
            no_log,frozen,no_debug,no_retired,initialized,selected,atomic_on,published,
            fresh,tag,flags,header,positive,fits,words,plan),fresh,header)


def captured_role_one_values_words(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                                   words: List[PointerWord],fields: SourceFields[w,h,m,n,entry,tuple_,name,count,words]) -> RoleValues(
    captured(finish_words(headed(n),n.next,words),n.next,tuple_,count),n.next,tuple_):
    # Transport actual reached observations across the existing exact
    # Memory Eq. The concrete literal plan specialization remains separate.
    return exact_model_roles(w,headed(n),n.next,tuple_,words,count,fields.source.reached,fields.roles)


def allocation_capture_function_header_words(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                                             words: List[PointerWord],fields: SourceFields[w,h,m,n,entry,tuple_,name,count,words]) -> Eq[
    cell(captured(finish_words(headed(n),n.next,words),n.next,tuple_,count),At(n.next,0),0),Count(nonneg(1))]:
    return exact_model_word(w,headed(n),n.next,tuple_,words,count,fields.source.reached,n.next,0,Count(nonneg(1)),fields.function_header)


def allocation_capture_tuple_header_words(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                                          words: List[PointerWord],fields: SourceFields[w,h,m,n,entry,tuple_,name,count,words]) -> Eq[
    cell(captured(finish_words(headed(n),n.next,words),n.next,tuple_,count),At(tuple_,0),0),Count(nonneg(count)+nonneg(1))]:
    return exact_model_word(w,headed(n),n.next,tuple_,words,count,fields.source.reached,tuple_,0,
        Count(nonneg(count)+nonneg(1)),fields.tuple_header)
