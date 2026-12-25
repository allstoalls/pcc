"""Neutral actual-source FUNC prefix proof, exact generated word plan.

Only ordinary private successful allocation and supplied live distinct tuple.
The actual source is unchanged. Keep the model word list neutral until the
checked concrete plan specialization. Whole Memory equality is required;
no pointwise substitute, arbitrary poststate, tracking or later GC claim.
"""
from __future__ import annotations

from pcc.proof.collector_counted_alloc import not_below_itself
from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_fresh_memory import Fresh, in_use
from pcc.proof.collector_refinement import differ, step
from pcc.proof.fixed_func_alloc import allocates, body_word, headed
from pcc.proof.fixed_func_alloc_source import ordinary_func_alloc
from pcc.proof.func_alloc_handoff import other_block_word
from pcc.proof.func_capture import captured
from pcc.proof.func_capture_prefix_model import InitDone, PrefixDone, capture_after_init, capture_given, exact_prefix, finish_words, initialize_witness
from pcc.proof.func_capture_source import func_capture_prefix, func_initial_words
from pcc.proof.func_capture_words import EmptyEnd, EmptyWord, EmptyWords, PointerWord, distinct_offsets, includes_offset
from pcc.proof.memory import At, Count, Done, Link, Memory, Null, Ptr, State, World, bind, is_null
from pcc.proof.prelude import Eq, List, Refl, Tt, cong, subst, sym, trans
from pcc.proof.root_transfer import disabled
from pcc.proof.runtime import Nat, nonneg, rewrite

def init_64(n: Memory,entry: Ptr,name: Ptr) -> Memory:
    return finish_words(headed(n),n.next,func_initial_words(entry,name))

def fresh_prefix_words(n: Memory,entry: Ptr,name: Ptr) -> EmptyWords[
    headed(n),n.next,func_initial_words(entry,name)]:
    # All actual first-nine fields are initialized from the previously
    # proved zero body; the source extractor supplies their exact order.
    return EmptyWord(body_word(n,16,Refl(),Refl(),Refl(),Refl()),
           EmptyWord(body_word(n,24,Refl(),Refl(),Refl(),Refl()),
           EmptyWord(body_word(n,32,Refl(),Refl(),Refl(),Refl()),
           EmptyWord(body_word(n,40,Refl(),Refl(),Refl(),Refl()),
           EmptyWord(body_word(n,48,Refl(),Refl(),Refl(),Refl()),
           EmptyWord(body_word(n,56,Refl(),Refl(),Refl(),Refl()),
           EmptyWord(body_word(n,72,Refl(),Refl(),Refl(),Refl()),
           EmptyWord(body_word(n,80,Refl(),Refl(),Refl(),Refl()),
           EmptyWord(body_word(n,88,Refl(),Refl(),Refl(),Refl()),
           EmptyEnd())))))))))

def tuple_before_fresh(n: Memory,fresh: Fresh(n),tuple_: Nat,count: Nat,
                       header: Eq[n.heap(tuple_)(0),Count(nonneg(count))]) -> Eq[tuple_<n.next,True]:
    return in_use(n,fresh,tuple_,0,rewrite(header,Refl()))

def tuple_apart(n: Memory,fresh: Fresh(n),tuple_: Nat,count: Nat,
                 header: Eq[n.heap(tuple_)(0),Count(nonneg(count))]) -> Eq[tuple_==n.next,False]:
    return differ(tuple_,n.next,lambda e: not_below_itself(tuple_,n.next,tuple_before_fresh(n,fresh,tuple_,count,header),e))


def exact_plan_empty(n: Memory,entry: Ptr,name: Ptr,words: List[PointerWord],
                     plan: Eq[words,func_initial_words(entry,name)]) -> EmptyWords[headed(n),n.next,words]:
    return subst(lambda ws: EmptyWords[headed(n),n.next,ws],sym(plan),fresh_prefix_words(n,entry,name))


def exact_plan_distinct(entry: Ptr,name: Ptr,words: List[PointerWord],
                        plan: Eq[words,func_initial_words(entry,name)]) -> Eq[distinct_offsets(words),True]:
    return trans(cong(lambda ws: distinct_offsets(ws),plan),Refl())


def exact_plan_without64(entry: Ptr,name: Ptr,words: List[PointerWord],
                         plan: Eq[words,func_initial_words(entry,name)]) -> Eq[includes_offset(words,64),False]:
    return trans(cong(lambda ws: includes_offset(ws,64),plan),Refl())


def actual_initialization_words(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
                                words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)]) -> InitDone[
    w,headed(n),n.next,tuple_,words]:
    return initialize_witness(w,headed(n),n.next,tuple_,words,
        exact_plan_empty(n,entry,name,words,plan),exact_plan_distinct(entry,name,words,plan),
        exact_plan_without64(entry,name,words,plan),body_word(n,64,Refl(),Refl(),Refl(),Refl()))


def actual_prefix_words(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,
                        fresh: Fresh(n),
                        initialized: Eq[n.globals(20),Count(nonneg(1))],
                        selected: Eq[n.globals(21),Count(nonneg(0))],
                        atomic_on: Eq[n.globals(22),Count(nonneg(1))],
                        no_log: Eq[n.globals(16),Count(nonneg(0))],
                        tag: Eq[n.heap(tuple_)(8),Count(nonneg(7))],
                        flags: Eq[n.heap(tuple_)(12),State(disabled())],
                        header: Eq[n.heap(tuple_)(0),Count(nonneg(count))],
                        positive: Eq[0<count,True],
                        fits: Eq[nonneg(count)+nonneg(1)<=nonneg(9223372036854775807),True],
                        words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)]) -> PrefixDone[
    w,headed(n),n.next,tuple_,words,count]:
    return capture_after_init(w,headed(n),n.next,tuple_,words,count,
        actual_initialization_words(w,n,entry,tuple_,name,words,plan),tuple_apart(n,fresh,tuple_,count,header),
        initialized,selected,atomic_on,no_log,
        trans(other_block_word(n,tuple_,8,tuple_apart(n,fresh,tuple_,count,header)),tag),
        trans(other_block_word(n,tuple_,12,tuple_apart(n,fresh,tuple_,count,header)),flags),
        trans(other_block_word(n,tuple_,0,tuple_apart(n,fresh,tuple_,count,header)),header),positive,fits)


def actual_source_words(w: World,h: Host,m: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
                        words: List[PointerWord],plan: Eq[words,func_initial_words(entry,name)]) -> Eq[
    bind(ordinary_func_alloc(w,h,m),lambda m: lambda obj: func_capture_prefix(w,m,obj,entry,At(tuple_,0),name)),
    bind(ordinary_func_alloc(w,h,m),lambda m: lambda obj: capture_given(w,m,obj,words,At(tuple_,0)))]:
    # The extractor's actual source and generic run coincide definitionally
    # with the generated plan; transport only plan equality, not any memory.
    return cong(lambda ws: bind(ordinary_func_alloc(w,h,m),
        lambda m: lambda obj: capture_given(w,m,obj,ws,At(tuple_,0))),sym(plan))


def generic_allocation_result(w: World, h: Host, m: Memory, n: Memory, entry: Ptr, tuple_: Nat, name: Ptr, count: Nat, entry_present: Eq[is_null(entry), False], gate_result: Eq[h.gate(m), n], room: Eq[w.room(n.next), True], no_log: Eq[n.globals(16), Count(nonneg(0))], frozen: Eq[n.globals(17), Count(nonneg(1))], no_debug: Eq[n.globals(18), Count(nonneg(0))], no_retired: Eq[n.globals(19), Link(Null())], initialized: Eq[n.globals(20), Count(nonneg(1))], selected: Eq[n.globals(21), Count(nonneg(0))], atomic_on: Eq[n.globals(22), Count(nonneg(1))], published: Eq[h.publish(At(n.next, 0)), nonneg(1)], fresh: Fresh(n), tag: Eq[n.heap(tuple_)(8), Count(nonneg(7))], flags: Eq[n.heap(tuple_)(12), State(disabled())], header: Eq[n.heap(tuple_)(0), Count(nonneg(count))], positive: Eq[0 < count, True], fits: Eq[nonneg(count) + nonneg(1) <= nonneg(9223372036854775807), True], words: List[PointerWord], plan: Eq[words, func_initial_words(entry, name)]) -> Eq[
    bind(ordinary_func_alloc(w,h,m),lambda m: lambda obj: capture_given(w,m,obj,words,At(tuple_,0))),
    Done(captured(finish_words(headed(n), n.next, words), n.next, tuple_, count), Tt())]:
    return step(allocates(w,h,m,n,gate_result,room,no_log,frozen,no_debug,no_retired,published),
        exact_prefix(w,headed(n),n.next,tuple_,words,count,
            actual_prefix_words(w,n,entry,tuple_,name,count,fresh,initialized,selected,atomic_on,no_log,
                                tag,flags,header,positive,fits,words,plan)))


def allocation_then_capture_words(w: World, h: Host, m: Memory, n: Memory, entry: Ptr, tuple_: Nat, name: Ptr, count: Nat, entry_present: Eq[is_null(entry), False], gate_result: Eq[h.gate(m), n], room: Eq[w.room(n.next), True], no_log: Eq[n.globals(16), Count(nonneg(0))], frozen: Eq[n.globals(17), Count(nonneg(1))], no_debug: Eq[n.globals(18), Count(nonneg(0))], no_retired: Eq[n.globals(19), Link(Null())], initialized: Eq[n.globals(20), Count(nonneg(1))], selected: Eq[n.globals(21), Count(nonneg(0))], atomic_on: Eq[n.globals(22), Count(nonneg(1))], published: Eq[h.publish(At(n.next, 0)), nonneg(1)], fresh: Fresh(n), tag: Eq[n.heap(tuple_)(8), Count(nonneg(7))], flags: Eq[n.heap(tuple_)(12), State(disabled())], header: Eq[n.heap(tuple_)(0), Count(nonneg(count))], positive: Eq[0 < count, True], fits: Eq[nonneg(count) + nonneg(1) <= nonneg(9223372036854775807), True], words: List[PointerWord], plan: Eq[words, func_initial_words(entry, name)]) -> Eq[
    bind(ordinary_func_alloc(w, h, m), lambda m: lambda obj: func_capture_prefix(w, m, obj, entry, At(tuple_, 0), name)),
    Done(captured(finish_words(headed(n), n.next, words), n.next, tuple_, count), Tt())]:
    return trans(actual_source_words(w,h,m,entry,tuple_,name,words,plan),
        generic_allocation_result(w, h, m, n, entry, tuple_, name, count, entry_present, gate_result, room, no_log, frozen, no_debug, no_retired, initialized, selected, atomic_on, published, fresh, tag, flags, header, positive, fits, words, plan))
