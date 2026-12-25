"""Execution and word observations for a finite ordered pointer-store prefix.

These are pure proof-side operations. The extractor supplies the exact
ordered offsets and values from the actual constructor, not a set or a
summary of the final writes. The checked interpreter runs each existing
store operation with its original failure semantics. A fresh zero word
and pairwise distinct offsets justify successful execution.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, bor_left, bor_right, nat_eq_refl, not_true, zero_add
from pcc.proof.collector_boolean import and_right_false
from pcc.proof.collector_refinement import and_left_false, branch, differ, distinct, step
from pcc.proof.memory import At, Cell, Done, Link, Memory, Out, Ptr, Zero, bind, cell, put, same_kind, store
from pcc.proof.prelude import Cons, Eq, List, Nil, Refl, Tt, Unit, cong, sym, trans
from pcc.proof.root_transfer import put_away
from pcc.proof.runtime import Bool, Data, Nat, rewrite


class PointerWord(Data):
    pass


@dataclass(frozen=True)
class Word(PointerWord):
    offset: Nat
    value: Ptr


def execute_words(m: Memory,fn: Ptr,words: List[PointerWord]) -> Out[Unit]:
    match words:
        case Nil():
            return Done(m,Tt())
        case Cons(first,rest):
            return bind(store(m,fn,first.offset,Link(first.value)),
                        lambda n: lambda _: execute_words(n,fn,rest))


def complete_words(m: Memory,owner: Nat,words: List[PointerWord]) -> Memory:
    match words:
        case Nil():
            return m
        case Cons(first,rest):
            return complete_words(put(m,At(owner,first.offset),0,Link(first.value)),owner,rest)


def includes_offset(words: List[PointerWord],offset: Nat) -> Bool:
    match words:
        case Nil():
            return False
        case Cons(first,rest):
            return first.offset==offset or includes_offset(rest,offset)


def distinct_offsets(words: List[PointerWord]) -> Bool:
    match words:
        case Nil():
            return True
        case Cons(first,rest):
            return not includes_offset(rest,first.offset) and distinct_offsets(rest)


class EmptyWords[m: Memory,owner: Nat,words: List[PointerWord]](Data):
    pass


@dataclass(frozen=True)
class EmptyEnd[m: Memory,owner: Nat](EmptyWords[m,owner,Nil()]):
    pass


@dataclass(frozen=True)
class EmptyWord[m: Memory,owner: Nat,first: PointerWord,rest: List[PointerWord]](
    EmptyWords[m,owner,Cons(first,rest)]
):
    zero: Eq[cell(m,At(owner,first.offset),0),Zero()]
    more: EmptyWords[m,owner,rest]


def rest_empty_after_store(m: Memory,owner: Nat,offset: Nat,value: Ptr,
                           words: List[PointerWord],empty: EmptyWords[m,owner,words],
                           apart: Eq[includes_offset(words,offset),False]) -> EmptyWords[
    put(m,At(owner,offset),0,Link(value)),owner,words]:
    match words,empty:
        case (Nil(),EmptyEnd()):
            return EmptyEnd()
        case (Cons(first,rest),EmptyWord(zero,more)):
            return EmptyWord(
                trans(put_away(m,owner,offset,Link(value),owner,first.offset,
                    and_left_false(first.offset==offset,owner==owner,
                        bor_left(first.offset==offset,includes_offset(rest,offset),apart))),zero),
                rest_empty_after_store(m,owner,offset,value,rest,more,
                    bor_right(first.offset==offset,includes_offset(rest,offset),apart)))


def write_from_zero(m: Memory,owner: Nat,offset: Nat,value: Ptr,
                    zero: Eq[cell(m,At(owner,offset),0),Zero()]) -> Eq[
    store(m,At(owner,0),offset,Link(value)),Done(put(m,At(owner,offset),0,Link(value)),Tt())]:
    # The actual source's base+offset and the canonical logical word
    # coincide by the checked natural-number equality, not by assumption.
    return trans(cong(lambda at: store(m,At(owner,at),0,Link(value)),zero_add(offset)),
                 branch(cong(lambda c: same_kind(c,Link(value)),zero),Refl()))


def all_writes_result(m: Memory,owner: Nat,words: List[PointerWord],
                      empty: EmptyWords[m,owner,words],distinct: Eq[distinct_offsets(words),True]) -> Eq[
    execute_words(m,At(owner,0),words),Done(complete_words(m,owner,words),Tt())]:
    match words,empty:
        case (Nil(),EmptyEnd()):
            return Refl()
        case (Cons(first,rest),EmptyWord(zero,more)):
            return step(write_from_zero(m,owner,first.offset,first.value,zero),
                all_writes_result(put(m,At(owner,first.offset),0,Link(first.value)),owner,rest,
                    rest_empty_after_store(m,owner,first.offset,first.value,rest,more,
                        not_true(includes_offset(rest,first.offset),
                            band_left(not includes_offset(rest,first.offset),distinct_offsets(rest),distinct))),
                    band_right(not includes_offset(rest,first.offset),distinct_offsets(rest),distinct)))


def value_after_words(words: List[PointerWord],offset: Nat,old: Cell) -> Cell:
    match words:
        case Nil():
            return old
        case Cons(first,rest):
            return value_after_words(rest,offset,Link(first.value) if offset==first.offset else old)


def own_word_step(m: Memory,owner: Nat,offset: Nat,first: PointerWord) -> Eq[
    cell(put(m,At(owner,first.offset),0,Link(first.value)),At(owner,offset),0),
    Link(first.value) if offset==first.offset else cell(m,At(owner,offset),0)]:
    return rewrite(nat_eq_refl(owner),Refl())


def own_word_result(m: Memory,owner: Nat,words: List[PointerWord],offset: Nat) -> Eq[
    cell(complete_words(m,owner,words),At(owner,offset),0),
    value_after_words(words,offset,cell(m,At(owner,offset),0))]:
    match words:
        case Nil():
            return Refl()
        case Cons(first,rest):
            return trans(own_word_result(put(m,At(owner,first.offset),0,Link(first.value)),owner,rest,offset),
                         cong(lambda old: value_after_words(rest,offset,old),own_word_step(m,owner,offset,first)))


def unwritten_value(words: List[PointerWord],offset: Nat,old: Cell,
                    absent: Eq[includes_offset(words,offset),False]) -> Eq[
    value_after_words(words,offset,old),old]:
    match words:
        case Nil():
            return Refl()
        case Cons(first,rest):
            return rewrite(differ(offset,first.offset,lambda e:
                distinct(first.offset,offset,bor_left(first.offset==offset,includes_offset(rest,offset),absent),sym(e))),
                unwritten_value(rest,offset,old,bor_right(first.offset==offset,includes_offset(rest,offset),absent)))


def untouched_word(m: Memory,owner: Nat,words: List[PointerWord],offset: Nat,
                    absent: Eq[includes_offset(words,offset),False]) -> Eq[
    cell(complete_words(m,owner,words),At(owner,offset),0),cell(m,At(owner,offset),0)]:
    return trans(own_word_result(m,owner,words,offset),
                 unwritten_value(words,offset,cell(m,At(owner,offset),0),absent))


def other_block_result(m: Memory,owner: Nat,words: List[PointerWord],b: Nat,o: Nat,
                       apart: Eq[b==owner,False]) -> Eq[
    cell(complete_words(m,owner,words),At(b,o),0),cell(m,At(b,o),0)]:
    match words:
        case Nil():
            return Refl()
        case Cons(first,rest):
            return trans(other_block_result(put(m,At(owner,first.offset),0,Link(first.value)),owner,rest,b,o,apart),
                         put_away(m,owner,first.offset,Link(first.value),b,o,
                                  and_right_false(o==first.offset,b==owner,apart)))


def global_word_result(m: Memory,owner: Nat,words: List[PointerWord],index: Nat) -> Eq[
    complete_words(m,owner,words).globals(index),m.globals(index)]:
    match words:
        case Nil():
            return Refl()
        case Cons(first,rest):
            return global_word_result(put(m,At(owner,first.offset),0,Link(first.value)),owner,rest,index)
