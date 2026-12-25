"""Source-bound ordinary FUNC lexical cut and conditional return.

The supplied capture and no temporary local are derived from actual source
execution. The preceding counted owner is the accepted exact reached
prefix, not a caller-supplied memory. The actual suffix takes one explicit
tracking action; neither its success nor preservation is asserted without
a separate action witness. Tracking, census and collection remain open.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collector_counted_alloc import writes_zero
from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_fresh_memory import Fresh
from pcc.proof.collector_refinement import step
from pcc.proof.fixed_func_alloc import headed, body_word
from pcc.proof.fixed_func_alloc_source import ordinary_func_alloc
from pcc.proof.func_capture_neutral_adapter import exact_plan_empty, exact_plan_distinct, exact_plan_without64
from pcc.proof.func_capture_prefix_model import InitDone, PrefixDone, RoleValues, finish_words, zero_after_words
from pcc.proof.func_capture_reached_ownership import PrefixOwnershipWords, actual_prefix_ownership, allocated_capture_heap
from pcc.proof.func_capture_reached_source import SourceReachedWords
from pcc.proof.func_capture_source import func_capture_prefix, func_initial_words
from pcc.proof.func_capture_words import PointerWord, all_writes_result, complete_words
from pcc.proof.func_lexical_return_source import CaptureLocals, Locals, LexicalCut, Cut, actual_capture_locals_prefix, actual_lexical_prefix, capture_locals_given, func_capture_tail_locals, func_return_suffix, initialize_locals_given, ordinary_named_return_with, ordinary_return_with
from pcc.proof.heap_safety import Good, Heap, Sound
from pcc.proof.memory import At, Count, Done, Link, Memory, Null, Out, Ptr, State, World, Zero, bind, cell, is_null, put
from pcc.proof.prelude import And, Both, Eq, List, Refl, Tt, Unit, cong, subst, sym, trans
from pcc.proof.root_transfer import disabled
from pcc.proof.runtime import Data, Fn, Nat, nonneg, rewrite


def capture_tail_locals_result(w: World,m: Memory,owner: Nat,tuple_: Nat,
                               zero: Eq[cell(m,At(owner,64),0),Zero()]) -> Eq[
    func_capture_tail_locals(w,m,At(owner,0),At(tuple_,0)),
    Done(put(m,At(owner,0),64,Link(Null())),Locals(At(tuple_,0),nonneg(0)))]:
    # The actual source local assignment is zero and the supplied At is
    # nonnull, so the tuple creator is not selected.
    return rewrite(writes_zero(m,owner,64,Link(Null()),zero),Refl())


def initialized_locals_model(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,words: List[PointerWord],
                             plan: Eq[words,func_initial_words(entry,name)]) -> Eq[
    initialize_locals_given(w,headed(n),At(n.next,0),words,At(tuple_,0)),
    Done(finish_words(headed(n),n.next,words),Locals(At(tuple_,0),nonneg(0)))]:
    # Same actual ordered initialization and same chosen capture slot.
    return step(all_writes_result(headed(n),n.next,words,exact_plan_empty(n,entry,name,words,plan),
                                  exact_plan_distinct(entry,name,words,plan)),
        capture_tail_locals_result(w,complete_words(headed(n),n.next,words),n.next,tuple_,
            zero_after_words(headed(n),n.next,words,64,exact_plan_without64(entry,name,words,plan),
                             body_word(n,64,Refl(),Refl(),Refl(),Refl()))))


def initialized_locals_at_reached(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,words: List[PointerWord],
                                  plan: Eq[words,func_initial_words(entry,name)],
                                  init: InitDone[w,headed(n),n.next,tuple_,words]) -> Eq[
    initialize_locals_given(w,headed(n),At(n.next,0),words,At(tuple_,0)),
    Done(init.post,Locals(At(tuple_,0),nonneg(0)))]:
    return trans(initialized_locals_model(w,n,entry,tuple_,name,words,plan),
                 cong(lambda p: Done(p,Locals(At(tuple_,0),nonneg(0))),sym(init.model)))


def capture_locals_at_reached(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,words: List[PointerWord],
                               plan: Eq[words,func_initial_words(entry,name)],
                               reached: PrefixDone[w,headed(n),n.next,tuple_,words,count]) -> Eq[
    capture_locals_given(w,headed(n),At(n.next,0),words,At(tuple_,0)),
    Done(reached.post,Locals(At(tuple_,0),nonneg(0)))]:
    return step(initialized_locals_at_reached(w,n,entry,tuple_,name,words,plan,reached.initial),
                step(reached.retaining,Refl()))


def exact_capture_locals_source(w: World,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,words: List[PointerWord],
                                plan: Eq[words,func_initial_words(entry,name)],
                                reached: PrefixDone[w,headed(n),n.next,tuple_,words,count]) -> Eq[
    actual_capture_locals_prefix(w,headed(n),At(n.next,0),entry,At(tuple_,0),name),
    Done(reached.post,Locals(At(tuple_,0),nonneg(0)))]:
    return trans(cong(lambda ws: capture_locals_given(w,headed(n),At(n.next,0),ws,At(tuple_,0)),sym(plan)),
                 capture_locals_at_reached(w,n,entry,tuple_,name,count,words,plan,reached))


def lexical_execution(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,words: List[PointerWord],
                      source: SourceReachedWords[w,h,m,n,entry,tuple_,name,count,words],
                      entry_present: Eq[is_null(entry),False]) -> Eq[
    actual_lexical_prefix(w,h,m,entry,At(tuple_,0),name),
    Done(source.reached.post,Cut(At(n.next,0),Locals(At(tuple_,0),nonneg(0))))]:
    # The actual entry guard and allocation result select this ordinary
    # prefix, and the returned local state follows from actual execution.
    return rewrite(entry_present,step(source.allocation,
                 step(exact_capture_locals_source(w,n,entry,tuple_,name,count,words,source.plan,source.reached),Refl())))


def forget_lexical(cut: Out[LexicalCut]) -> Out[Unit]:
    return bind(cut,lambda m: lambda _: Done(m,Tt()))


def lexical_project_prior(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,count: Nat,words: List[PointerWord],
                           source: SourceReachedWords[w,h,m,n,entry,tuple_,name,count,words],
                           execution: Eq[actual_lexical_prefix(w,h,m,entry,At(tuple_,0),name),
                               Done(source.reached.post,Cut(At(n.next,0),Locals(At(tuple_,0),nonneg(0))))]) -> Eq[
    forget_lexical(actual_lexical_prefix(w,h,m,entry,At(tuple_,0),name)),
    bind(ordinary_func_alloc(w,h,m),lambda m: lambda fn: func_capture_prefix(w,m,fn,entry,At(tuple_,0),name))]:
    # An exact whole Out equality to the prior accepted actual source
    # prefix (on the proved successful ordinary path), not a cell model.
    return trans(cong(forget_lexical,execution),sym(source.source_run))


class OwnedLexical[w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord]](Data):
    pass


@dataclass(frozen=True)
class LexicalOwned[w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord]](
    OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words]
):
    owned: PrefixOwnershipWords[w,h,m,n,entry,tuple_,name,heap,words]
    execution: Eq[actual_lexical_prefix(w,h,m,entry,At(tuple_,0),name),
                  Done(owned.fields.source.reached.post,Cut(At(n.next,0),Locals(At(tuple_,0),nonneg(0))))]
    prior_projection: Eq[forget_lexical(actual_lexical_prefix(w,h,m,entry,At(tuple_,0),name)),
                         bind(ordinary_func_alloc(w,h,m),
                              lambda m: lambda fn: func_capture_prefix(w,m,fn,entry,At(tuple_,0),name))]


def pack_lexical_owned(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord],
                       owned: PrefixOwnershipWords[w,h,m,n,entry,tuple_,name,heap,words],
                       execution: Eq[actual_lexical_prefix(w,h,m,entry,At(tuple_,0),name),
                            Done(owned.fields.source.reached.post,Cut(At(n.next,0),Locals(At(tuple_,0),nonneg(0))))]) -> OwnedLexical[
    w,h,m,n,entry,tuple_,name,heap,words]:
    return LexicalOwned(owned,execution,lexical_project_prior(w,h,m,n,entry,tuple_,name,heap.counts(tuple_),words,
                            owned.fields.source,execution))


def make_lexical_owned(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord],
                       owned: PrefixOwnershipWords[w,h,m,n,entry,tuple_,name,heap,words],
                       entry_present: Eq[is_null(entry),False]) -> OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words]:
    return pack_lexical_owned(w,h,m,n,entry,tuple_,name,heap,words,owned,
            lexical_execution(w,h,m,n,entry,tuple_,name,heap.counts(tuple_),words,owned.fields.source,entry_present))


class CompletedTrackAction[tracking: Fn[Memory,Ptr,Out[Unit]],before: Memory,model: Heap,owner: Nat,tuple_: Nat](Data):
    """Explicit future tracking obligation, NOT established by this module."""
    pass


@dataclass(frozen=True)
class PreservingTrackAction[tracking: Fn[Memory,Ptr,Out[Unit]],before: Memory,model: Heap,owner: Nat,tuple_: Nat](
    CompletedTrackAction[tracking,before,model,owner,tuple_]
):
    after: Memory
    after_model: Heap
    execution: Eq[tracking(before)(At(owner,0)),Done(after,Tt())]
    same_model: Eq[after_model,model]
    function_count_same: Eq[cell(after,At(owner,0),0),cell(before,At(owner,0),0)]
    tuple_count_same: Eq[cell(after,At(tuple_,0),0),cell(before,At(tuple_,0),0)]
    function_tag_same: Eq[cell(after,At(owner,8),0),cell(before,At(owner,8),0)]
    role24_same: Eq[cell(after,At(owner,24),0),cell(before,At(owner,24),0)]
    role32_same: Eq[cell(after,At(owner,32),0),cell(before,At(owner,32),0)]
    role64_same: Eq[cell(after,At(owner,64),0),cell(before,At(owner,64),0)]
    role80_same: Eq[cell(after,At(owner,80),0),cell(before,At(owner,80),0)]
    role88_same: Eq[cell(after,At(owner,88),0),cell(before,At(owner,88),0)]


def ordinary_suffix_once(w: World,tracking: Fn[Memory,Ptr,Out[Unit]],before: Memory,owner: Nat,tuple_: Nat,after: Memory,
                         completed: Eq[tracking(before)(At(owner,0)),Done(after,Tt())]) -> Eq[
    func_return_suffix(w,tracking,before,At(owner,0),At(tuple_,0),nonneg(0),Null()),
    Done(after,At(owner,0))]:
    # Exact actual suffix: both lexical guards select the no-op path,
    # one explicit tracking action completes, same owner returned.
    return step(completed,Refl())


def conditional_named_return(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord],
                             lexical: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
                             tracking: Fn[Memory,Ptr,Out[Unit]],
                             action: CompletedTrackAction[tracking,lexical.owned.fields.source.reached.post,allocated_capture_heap(n,heap,tuple_),n.next,tuple_]) -> Eq[
    ordinary_named_return_with(w,h,tracking,m,entry,At(tuple_,0),name),
    Done(action.after,At(n.next,0))]:
    return step(lexical.execution,ordinary_suffix_once(w,tracking,lexical.owned.fields.source.reached.post,
                n.next,tuple_,action.after,action.execution))


def conditional_ordinary_return(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,heap: Heap,words: List[PointerWord],
                                lexical: OwnedLexical[w,h,m,n,entry,tuple_,Null(),heap,words],
                                tracking: Fn[Memory,Ptr,Out[Unit]],
                                action: CompletedTrackAction[tracking,lexical.owned.fields.source.reached.post,allocated_capture_heap(n,heap,tuple_),n.next,tuple_]) -> Eq[
    ordinary_return_with(w,h,tracking,m,entry,At(tuple_,0)),Done(action.after,At(n.next,0))]:
    return conditional_named_return(w,h,m,n,entry,tuple_,Null(),heap,words,lexical,tracking,action)


def conditional_model_sound(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord],
                             lexical: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
                             tracking: Fn[Memory,Ptr,Out[Unit]],
                             action: CompletedTrackAction[tracking,lexical.owned.fields.source.reached.post,allocated_capture_heap(n,heap,tuple_),n.next,tuple_]) -> Sound[action.after_model]:
    return subst(lambda k: Sound[k],sym(action.same_model),lexical.owned.sound)


def lexical_heap_owners_eq(a: Heap,b: Heap,x: Nat,e: Eq[a,b]) -> Eq[a.owners(x),b.owners(x)]:
    match e:
        case Refl():
            return Refl()


def lexical_heap_count_word_eq(a: Heap,b: Heap,x: Nat,e: Eq[a,b]) -> Eq[
    Count(nonneg(a.counts(x))),Count(nonneg(b.counts(x)))]:
    match e:
        case Refl():
            return Refl()


def lexical_heap_owned_eq(a: Heap,b: Heap,x: Nat,e: Eq[a,b]) -> Eq[1<=a.owners(x),1<=b.owners(x)]:
    match e:
        case Refl():
            return Refl()


def conditional_same_owner(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord],
                            lexical: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
                            tracking: Fn[Memory,Ptr,Out[Unit]],
                            action: CompletedTrackAction[tracking,lexical.owned.fields.source.reached.post,allocated_capture_heap(n,heap,tuple_),n.next,tuple_]) -> Eq[
    action.after_model.owners(n.next),1]:
    return trans(lexical_heap_owners_eq(action.after_model,allocated_capture_heap(n,heap,tuple_),n.next,action.same_model),lexical.owned.function_owner)


def owner_is_live(h: Heap,owner: Nat,sound: Sound[h],one: Eq[h.owners(owner),1]) -> Eq[h.live(owner),True]:
    match sound:
        case Good(_,_,_,owned,_,_):
            return owned(owner)(rewrite(one,Refl()))


def conditional_owner_live(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord],
                            lexical: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
                            tracking: Fn[Memory,Ptr,Out[Unit]],
                            action: CompletedTrackAction[tracking,lexical.owned.fields.source.reached.post,allocated_capture_heap(n,heap,tuple_),n.next,tuple_]) -> Eq[
    action.after_model.live(n.next),True]:
    return owner_is_live(action.after_model,n.next,
        conditional_model_sound(w,h,m,n,entry,tuple_,name,heap,words,lexical,tracking,action),
        conditional_same_owner(w,h,m,n,entry,tuple_,name,heap,words,lexical,tracking,action))


def conditional_counts(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord],
                        lexical: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
                        tracking: Fn[Memory,Ptr,Out[Unit]],
                        action: CompletedTrackAction[tracking,lexical.owned.fields.source.reached.post,allocated_capture_heap(n,heap,tuple_),n.next,tuple_]) -> And[
    Eq[cell(action.after,At(n.next,0),0),Count(nonneg(action.after_model.counts(n.next)))],
    Eq[cell(action.after,At(tuple_,0),0),Count(nonneg(action.after_model.counts(tuple_)))]]:
    return Both(trans(action.function_count_same,trans(lexical.owned.function_actual_count,
                         lexical_heap_count_word_eq(allocated_capture_heap(n,heap,tuple_),action.after_model,n.next,sym(action.same_model)))),
                trans(action.tuple_count_same,trans(lexical.owned.actual_count,
                         lexical_heap_count_word_eq(allocated_capture_heap(n,heap,tuple_),action.after_model,tuple_,sym(action.same_model)))))


def conditional_roles(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord],
                       lexical: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
                       tracking: Fn[Memory,Ptr,Out[Unit]],
                       action: CompletedTrackAction[tracking,lexical.owned.fields.source.reached.post,allocated_capture_heap(n,heap,tuple_),n.next,tuple_]) -> RoleValues(
    action.after,n.next,tuple_):
    return Both(trans(action.role24_same,lexical.owned.role_words.left),
           Both(trans(action.role32_same,lexical.owned.role_words.right.left),
           Both(trans(action.role64_same,lexical.owned.role_words.right.right.left),
           Both(trans(action.role80_same,lexical.owned.role_words.right.right.right.left),
                trans(action.role88_same,lexical.owned.role_words.right.right.right.right)))))


def conditional_caller_owned(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord],
                            lexical: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
                            tracking: Fn[Memory,Ptr,Out[Unit]],
                            action: CompletedTrackAction[tracking,lexical.owned.fields.source.reached.post,allocated_capture_heap(n,heap,tuple_),n.next,tuple_]) -> Eq[
    1<=action.after_model.owners(tuple_),True]:
    return trans(lexical_heap_owned_eq(action.after_model,allocated_capture_heap(n,heap,tuple_),tuple_,action.same_model),lexical.owned.caller_still_owned)


def conditional_function_tag(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,heap: Heap,words: List[PointerWord],
                             lexical: OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
                             tracking: Fn[Memory,Ptr,Out[Unit]],
                             action: CompletedTrackAction[tracking,lexical.owned.fields.source.reached.post,allocated_capture_heap(n,heap,tuple_),n.next,tuple_]) -> Eq[
    cell(action.after,At(n.next,8),0),Count(nonneg(9))]:
    return trans(action.function_tag_same,lexical.owned.fields.function_tag)


def actual_supplied_lexical_owned(w: World, h: Host, m: Memory, n: Memory, entry: Ptr, tuple_: Nat, name: Ptr, heap: Heap, entry_present: Eq[is_null(entry), False], gate_result: Eq[h.gate(m), n], room: Eq[w.room(n.next), True], no_log: Eq[n.globals(16), Count(nonneg(0))], frozen: Eq[n.globals(17), Count(nonneg(1))], no_debug: Eq[n.globals(18), Count(nonneg(0))], no_retired: Eq[n.globals(19), Link(Null())], initialized: Eq[n.globals(20), Count(nonneg(1))], selected: Eq[n.globals(21), Count(nonneg(0))], atomic_on: Eq[n.globals(22), Count(nonneg(1))], published: Eq[h.publish(At(n.next, 0)), nonneg(1)], fresh: Fresh(n), tag: Eq[n.heap(tuple_)(8), Count(nonneg(7))], flags: Eq[n.heap(tuple_)(12), State(disabled())], header: Eq[n.heap(tuple_)(0), Count(nonneg(heap.counts(tuple_)))], positive: Eq[0 < heap.counts(tuple_), True], fits: Eq[nonneg(heap.counts(tuple_)) + nonneg(1) <= nonneg(9223372036854775807), True], old_sound: Sound[heap], old_tuple_live: Eq[heap.live(tuple_), True], new: Eq[heap.live(n.next), False], no_owner: Eq[heap.owners(n.next), 0], no_count: Eq[heap.counts(n.next), 0], caller_owned: Eq[1 <= heap.owners(tuple_), True], words: List[PointerWord], plan: Eq[words, func_initial_words(entry, name)]) -> OwnedLexical[w,h,m,n,entry,tuple_,name,heap,words]:
    # The actual source-prefix and local model witness is constructed here
    # from the original exact source and ownership premises.
    return make_lexical_owned(w,h,m,n,entry,tuple_,name,heap,words,
        actual_prefix_ownership(w, h, m, n, entry, tuple_, name, heap, entry_present, gate_result, room, no_log, frozen, no_debug, no_retired, initialized, selected, atomic_on, published, fresh, tag, flags, header, positive, fits, old_sound, old_tuple_live, new, no_owner, no_count, caller_owned, words, plan),entry_present)
