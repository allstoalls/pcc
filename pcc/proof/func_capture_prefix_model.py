"""Indexed witness of the ordinary constructor's actual initialized capture prefix.

The exact source-derived ordered pointer stores remain the existing
interpreter. A reached Memory is named in a witness together with actual
execution equality, exact model identity and word-by-word observations.
Proof construction never assumes an intermediate memory or treats a
pointwise observation as functional extensional equality. The symbolic
word list stays abstract until source specialization.

Scope: supplied ordinary tuple and already valid private FUNC storage,
through its retaining capture store only. Tracking, temporary/self owner
paths, completed constructor return, registered roots and collection
are separate obligations.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collector_boolean import and_right_false
from pcc.proof.collector_counted_alloc import writes_zero
from pcc.proof.collector_refinement import step
from pcc.proof.described_copy import incremented
from pcc.proof.func_capture import captured, capture_slot_value, capture_store_result, other_word_kept
from pcc.proof.func_capture_source import func_capture_tail, pcc_gc_store_ptr
from pcc.proof.func_capture_words import EmptyWords, PointerWord, all_writes_result, complete_words, distinct_offsets, execute_words, global_word_result, includes_offset, other_block_result, own_word_result, untouched_word, value_after_words
from pcc.proof.memory import At, Cell, Count, Done, Link, Memory, Null, Out, Ptr, State, World, Zero, bind, cell, item, put, same_ptr
from pcc.proof.prelude import And, Cons, Eq, List, Nil, Refl, Tt, Unit, cong, subst, sym, trans
from pcc.proof.root_transfer import disabled, put_away, put_here
from pcc.proof.runtime import Data, Fn, Nat, Pi, Type, nonneg, rewrite


def initialize_given(w: World,m: Memory,fn: Ptr,words: List[PointerWord],captures: Ptr) -> Out[Ptr]:
    return bind(execute_words(m,fn,words),lambda n: lambda _: func_capture_tail(w,n,fn,captures))

def capture_given(w: World,m: Memory,fn: Ptr,words: List[PointerWord],captures: Ptr) -> Out[Unit]:
    return bind(initialize_given(w,m,fn,words,captures),
                lambda n: lambda c: pcc_gc_store_ptr(w,n,fn,item(fn,nonneg(64)),c))

def finish_words(m: Memory,owner: Nat,words: List[PointerWord]) -> Memory:
    return put(complete_words(m,owner,words),At(owner,0),64,Link(Null()))

def capture_tail_result(w: World,m: Memory,owner: Nat,tuple_: Nat,
                        zero: Eq[cell(m,At(owner,64),0),Zero()]) -> Eq[
    func_capture_tail(w,m,At(owner,0),At(tuple_,0)),
    Done(put(m,At(owner,0),64,Link(Null())),At(tuple_,0))]:
    # A supplied ordinary tuple does not enter the new-capture branch.
    return rewrite(writes_zero(m,owner,64,Link(Null()),zero),Refl())

def zero_after_words(m: Memory,owner: Nat,words: List[PointerWord],offset: Nat,
                     absent: Eq[includes_offset(words,offset),False],
                     zero: Eq[cell(m,At(owner,offset),0),Zero()]) -> Eq[
    cell(complete_words(m,owner,words),At(owner,offset),0),Zero()]:
    return trans(untouched_word(m,owner,words,offset,absent),zero)

def initialize_given_result(w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],
                            empty: EmptyWords[m,owner,words],unique: Eq[distinct_offsets(words),True],
                            no64: Eq[includes_offset(words,64),False],
                            zero64: Eq[cell(m,At(owner,64),0),Zero()]) -> Eq[
    initialize_given(w,m,At(owner,0),words,At(tuple_,0)),Done(finish_words(m,owner,words),At(tuple_,0))]:
    return step(all_writes_result(m,owner,words,empty,unique),
        capture_tail_result(w,complete_words(m,owner,words),owner,tuple_,
                            zero_after_words(m,owner,words,64,no64,zero64)))

def finish_other_word(m: Memory,owner: Nat,words: List[PointerWord],b: Nat,o: Nat,
                      apart: Eq[b==owner,False]) -> Eq[
    cell(finish_words(m,owner,words),At(b,o),0),cell(m,At(b,o),0)]:
    return trans(put_away(complete_words(m,owner,words),owner,64,Link(Null()),b,o,
                          and_right_false(o==64,b==owner,apart)),
                 other_block_result(m,owner,words,b,o,apart))

def finish_global_word(m: Memory,owner: Nat,words: List[PointerWord],index: Nat) -> Eq[
    finish_words(m,owner,words).globals(index),m.globals(index)]:
    return global_word_result(m,owner,words,index)

def finish_slot64(m: Memory,owner: Nat,words: List[PointerWord]) -> Eq[
    cell(finish_words(m,owner,words),At(owner,64),0),Link(Null())]:
    return put_here(complete_words(m,owner,words),owner,64,Link(Null()))

def finish_value_at(m: Memory,owner: Nat,words: List[PointerWord],offset: Nat,
                     apart: Eq[same_ptr(At(owner,offset),At(owner,64)),False]) -> Eq[
    cell(finish_words(m,owner,words),At(owner,offset),0),value_after_words(words,offset,cell(m,At(owner,offset),0))]:
    return trans(put_away(complete_words(m,owner,words),owner,64,Link(Null()),owner,offset,apart),
                 own_word_result(m,owner,words,offset))

def finish_old_word(m: Memory,owner: Nat,words: List[PointerWord],offset: Nat,value: Cell,
                    no_write: Eq[includes_offset(words,offset),False],
                    apart: Eq[same_ptr(At(owner,offset),At(owner,64)),False],
                    prior: Eq[cell(m,At(owner,offset),0),value]) -> Eq[
    cell(finish_words(m,owner,words),At(owner,offset),0),value]:
    return trans(put_away(complete_words(m,owner,words),owner,64,Link(Null()),owner,offset,apart),
                 trans(untouched_word(m,owner,words,offset,no_write),prior))


def complete_next(m: Memory,owner: Nat,words: List[PointerWord]) -> Eq[
    complete_words(m,owner,words).next,m.next]:
    match words:
        case Nil():
            return Refl()
        case Cons(first,rest):
            return complete_next(put(m,At(owner,first.offset),0,Link(first.value)),owner,rest)


def finish_next(m: Memory,owner: Nat,words: List[PointerWord]) -> Eq[
    finish_words(m,owner,words).next,m.next]:
    return complete_next(m,owner,words)


class InitDone[w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord]](Data):
    """A reached memory and exact successful ordinary initialization."""
    pass


@dataclass(frozen=True)
class Initialized[w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord]](
    InitDone[w,m,owner,tuple_,words]
):
    post: Memory
    execution: Eq[initialize_given(w,m,At(owner,0),words,At(tuple_,0)),Done(post,At(tuple_,0))]
    model: Eq[post,finish_words(m,owner,words)]
    empty64: Eq[cell(post,At(owner,64),0),Link(Null())]
    globals_same: Pi[Nat,lambda i: Eq[post.globals(i),m.globals(i)]]
    other_same: Pi[Nat,lambda b: Pi[Nat,lambda o: Fn[Eq[b==owner,False],Eq[cell(post,At(b,o),0),cell(m,At(b,o),0)]]]]
    own_value: Pi[Nat,lambda o: Fn[Eq[same_ptr(At(owner,o),At(owner,64)),False],
        Eq[cell(post,At(owner,o),0),value_after_words(words,o,cell(m,At(owner,o),0))]]]
    unwritten: Pi[Nat,lambda o: Fn[Eq[includes_offset(words,o),False],Eq[same_ptr(At(owner,o),At(owner,64)),False],
        Eq[cell(post,At(owner,o),0),cell(m,At(owner,o),0)]]]
    next_same: Eq[post.next,m.next]


def initialize_witness(w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],
                        empty: EmptyWords[m,owner,words],unique: Eq[distinct_offsets(words),True],
                        no64: Eq[includes_offset(words,64),False],zero64: Eq[cell(m,At(owner,64),0),Zero()]) -> InitDone[w,m,owner,tuple_,words]:
    return Initialized(finish_words(m,owner,words),
        initialize_given_result(w,m,owner,tuple_,words,empty,unique,no64,zero64),Refl(),
        finish_slot64(m,owner,words),lambda i: finish_global_word(m,owner,words,i),
        lambda b: lambda o: lambda apart: finish_other_word(m,owner,words,b,o,apart),
        lambda o: lambda apart: finish_value_at(m,owner,words,o,apart),
        lambda o: lambda absent: lambda apart: finish_old_word(m,owner,words,o,cell(m,At(owner,o),0),absent,apart,Refl()),
        finish_next(m,owner,words))


def retain_from_init(w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],count: Nat,
                     init: InitDone[w,m,owner,tuple_,words],apart: Eq[tuple_==owner,False],
                     initialized: Eq[m.globals(20),Count(nonneg(1))],
                     selected: Eq[m.globals(21),Count(nonneg(0))],
                     atomic_on: Eq[m.globals(22),Count(nonneg(1))],
                     no_log: Eq[m.globals(16),Count(nonneg(0))],
                     tag: Eq[m.heap(tuple_)(8),Count(nonneg(7))],
                     flags: Eq[m.heap(tuple_)(12),State(disabled())],
                     header: Eq[m.heap(tuple_)(0),Count(nonneg(count))],
                     positive: Eq[0<count,True],
                     fits: Eq[nonneg(count)+nonneg(1)<=nonneg(9223372036854775807),True]) -> Eq[
    pcc_gc_store_ptr(w,init.post,At(owner,0),At(owner,64),At(tuple_,0)),Done(captured(init.post,owner,tuple_,count),Tt())]:
    return capture_store_result(w,init.post,owner,tuple_,count,
        trans(init.globals_same(20),initialized),trans(init.globals_same(21),selected),
        trans(init.globals_same(22),atomic_on),trans(init.globals_same(16),no_log),
        trans(init.other_same(tuple_)(8)(apart),tag),trans(init.other_same(tuple_)(12)(apart),flags),
        trans(init.other_same(tuple_)(0)(apart),header),positive,fits,init.empty64)


def memory_capture_count(m: Memory,owner: Nat,tuple_: Nat,count: Nat) -> Eq[
    cell(captured(m,owner,tuple_,count),At(tuple_,0),0),Count(nonneg(count)+nonneg(1))]:
    return trans(put_away(incremented(m,tuple_,count),owner,64,Link(At(tuple_,0)),tuple_,0,Refl()),
                 put_here(m,tuple_,0,Count(nonneg(count)+nonneg(1))))


class PrefixDone[w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],count: Nat](Data):
    """Reached initialized and captured states, with exact source/model Eq."""
    pass


@dataclass(frozen=True)
class CaptureReached[w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],count: Nat](
    PrefixDone[w,m,owner,tuple_,words,count]
):
    initial: InitDone[w,m,owner,tuple_,words]
    post: Memory
    retaining: Eq[pcc_gc_store_ptr(w,initial.post,At(owner,0),At(owner,64),At(tuple_,0)),Done(post,Tt())]
    execution: Eq[capture_given(w,m,At(owner,0),words,At(tuple_,0)),Done(post,Tt())]
    model: Eq[post,captured(initial.post,owner,tuple_,count)]
    capture_cell: Eq[cell(post,At(owner,64),0),Link(At(tuple_,0))]
    target_count: Eq[cell(post,At(tuple_,0),0),Count(nonneg(count)+nonneg(1))]
    other_same: Pi[Nat,lambda b: Pi[Nat,lambda o: Fn[Eq[same_ptr(At(b,o),At(owner,64)),False],
        Eq[same_ptr(At(b,o),At(tuple_,0)),False],Eq[cell(post,At(b,o),0),cell(initial.post,At(b,o),0)]]]]
    globals_same: Pi[Nat,lambda i: Eq[post.globals(i),initial.post.globals(i)]]
    next_same: Eq[post.next,initial.post.next]


def reach_capture(w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],count: Nat,
                  init: InitDone[w,m,owner,tuple_,words],
                  retained: Eq[pcc_gc_store_ptr(w,init.post,At(owner,0),At(owner,64),At(tuple_,0)),
                               Done(captured(init.post,owner,tuple_,count),Tt())]) -> PrefixDone[w,m,owner,tuple_,words,count]:
    return CaptureReached(init,captured(init.post,owner,tuple_,count),retained,step(init.execution,retained),Refl(),
        capture_slot_value(init.post,owner,tuple_,count),memory_capture_count(init.post,owner,tuple_,count),
        lambda b: lambda o: lambda slot: lambda header: other_word_kept(init.post,owner,tuple_,count,b,o,slot,header),
        lambda i: Refl(),Refl())


def capture_after_init(w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],count: Nat,
                       init: InitDone[w,m,owner,tuple_,words],apart: Eq[tuple_==owner,False],
                       initialized: Eq[m.globals(20),Count(nonneg(1))],
                       selected: Eq[m.globals(21),Count(nonneg(0))],
                       atomic_on: Eq[m.globals(22),Count(nonneg(1))],
                       no_log: Eq[m.globals(16),Count(nonneg(0))],
                       tag: Eq[m.heap(tuple_)(8),Count(nonneg(7))],
                       flags: Eq[m.heap(tuple_)(12),State(disabled())],
                       header: Eq[m.heap(tuple_)(0),Count(nonneg(count))],
                       positive: Eq[0<count,True],
                       fits: Eq[nonneg(count)+nonneg(1)<=nonneg(9223372036854775807),True]) -> PrefixDone[w,m,owner,tuple_,words,count]:
    return reach_capture(w,m,owner,tuple_,words,count,init,
        retain_from_init(w,m,owner,tuple_,words,count,init,apart,initialized,selected,atomic_on,no_log,tag,flags,header,positive,fits))


def valid_prefix_witness(w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],count: Nat,
                         empty: EmptyWords[m,owner,words],unique: Eq[distinct_offsets(words),True],
                         no64: Eq[includes_offset(words,64),False],zero64: Eq[cell(m,At(owner,64),0),Zero()],
                         apart: Eq[tuple_==owner,False],
                         initialized: Eq[m.globals(20),Count(nonneg(1))],
                         selected: Eq[m.globals(21),Count(nonneg(0))],
                         atomic_on: Eq[m.globals(22),Count(nonneg(1))],
                         no_log: Eq[m.globals(16),Count(nonneg(0))],
                         tag: Eq[m.heap(tuple_)(8),Count(nonneg(7))],
                         flags: Eq[m.heap(tuple_)(12),State(disabled())],
                         header: Eq[m.heap(tuple_)(0),Count(nonneg(count))],
                         positive: Eq[0<count,True],
                         fits: Eq[nonneg(count)+nonneg(1)<=nonneg(9223372036854775807),True]) -> PrefixDone[w,m,owner,tuple_,words,count]:
    return capture_after_init(w,m,owner,tuple_,words,count,initialize_witness(w,m,owner,tuple_,words,empty,unique,no64,zero64),
        apart,initialized,selected,atomic_on,no_log,tag,flags,header,positive,fits)


def prefix_model(w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],count: Nat,
                 reached: PrefixDone[w,m,owner,tuple_,words,count]) -> Eq[
    reached.post,captured(finish_words(m,owner,words),owner,tuple_,count)]:
    return trans(reached.model,cong(lambda p: captured(p,owner,tuple_,count),reached.initial.model))


def exact_prefix(w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],count: Nat,
                 reached: PrefixDone[w,m,owner,tuple_,words,count]) -> Eq[
    capture_given(w,m,At(owner,0),words,At(tuple_,0)),Done(captured(finish_words(m,owner,words),owner,tuple_,count),Tt())]:
    return trans(reached.execution,cong(lambda p: Done(p,Tt()),prefix_model(w,m,owner,tuple_,words,count,reached)))


def exact_model_word(w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],count: Nat,
                     reached: PrefixDone[w,m,owner,tuple_,words,count],b: Nat,o: Nat,value: Cell,
                     observed: Eq[cell(reached.post,At(b,o),0),value]) -> Eq[
    cell(captured(finish_words(m,owner,words),owner,tuple_,count),At(b,o),0),value]:
    return trans(sym(cong(lambda p: cell(p,At(b,o),0),prefix_model(w,m,owner,tuple_,words,count,reached))),observed)


def RoleValues(m: Memory,owner: Nat,tuple_: Nat) -> Type:
    return And[Eq[cell(m,At(owner,24),0),Link(Null())],
        And[Eq[cell(m,At(owner,32),0),Link(Null())],
            And[Eq[cell(m,At(owner,64),0),Link(At(tuple_,0))],
                And[Eq[cell(m,At(owner,80),0),Link(Null())],Eq[cell(m,At(owner,88),0),Link(Null())]]]]]


def exact_model_roles(w: World,m: Memory,owner: Nat,tuple_: Nat,words: List[PointerWord],count: Nat,
                      reached: PrefixDone[w,m,owner,tuple_,words,count],
                      observed: RoleValues(reached.post,owner,tuple_)) -> RoleValues(captured(finish_words(m,owner,words),owner,tuple_,count),owner,tuple_):
    return subst(lambda p: RoleValues(p,owner,tuple_),prefix_model(w,m,owner,tuple_,words,count,reached),observed)
