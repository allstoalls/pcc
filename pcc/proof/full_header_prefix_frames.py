"""Checked representation-frame draft for the same selected lexical writes.

The relation is the existing HeaderPair, not equality of the two physical
word representations. Only equal writes away from the distinguished
header cell are used.
"""

from __future__ import annotations

from pcc.proof.arithmetic import bor_left, bor_right, nat_eq_of_eq
from pcc.proof.collector_refinement import and_left_false, differ, true_is_false
from pcc.proof.full_func_header_alloc import HeaderPair, PairedHeader
from pcc.proof.full_func_header_alloc_source import full_flags_offset
from pcc.proof.func_capture import captured
from pcc.proof.func_capture_prefix_model import PrefixDone, finish_words, prefix_model
from pcc.proof.func_capture_words import EmptyEnd, EmptyWord, EmptyWords, PointerWord, complete_words, includes_offset
from pcc.proof.described_copy import incremented
from pcc.proof.memory import At, Cell, Count, Link, Memory, Null, World, cell, put, same_ptr
from pcc.proof.prelude import Cons, Eq, List, Nil, Refl, cong, subst, sym, trans
from pcc.proof.root_transfer import put_away
from pcc.proof.runtime import Nat, nonneg


def reverse_neq(a: Nat,b: Nat,apart: Eq[a==b,False]) -> Eq[b==a,False]:
    return differ(b,a,lambda e:true_is_false(a==b,nat_eq_of_eq(a,b,sym(e)),apart))


def same_write_word(full: Memory,projected: Memory,wb: Nat,wo: Nat,value: Cell,
                    b: Nat,o: Nat,prior: Eq[cell(full,At(b,o),0),cell(projected,At(b,o),0)]) -> Eq[
    cell(put(full,At(wb,wo),0,value),At(b,o),0),cell(put(projected,At(wb,wo),0,value),At(b,o),0)]:
    # The actual memory put model uses the identical conditional at every
    # address in both memories. Congruence preserves the known pointwise Eq.
    return cong(lambda before:(value if b==wb else before) if o==wo else before,prior)


def pair_same_write(full: Memory,projected: Memory,owner: Nat,word: Nat,wb: Nat,wo: Nat,value: Cell,
                    before: HeaderPair[full,projected,owner,word],
                    header_apart: Eq[same_ptr(At(owner,full_flags_offset()),At(wb,wo)),False]) -> HeaderPair[
    put(full,At(wb,wo),0,value),put(projected,At(wb,wo),0,value),owner,word]:
    return PairedHeader(
        trans(put_away(full,wb,wo,value,owner,full_flags_offset(),header_apart),before.numeric_word),
        trans(put_away(projected,wb,wo,value,owner,full_flags_offset(),header_apart),before.semantic_word),
        before.signed_bound,
        lambda b:lambda o:lambda apart:same_write_word(full,projected,wb,wo,value,b,o,before.other_same(b)(o)(apart)),
        before.globals_same,before.next_same)


def paired_empty_words(full: Memory,projected: Memory,owner: Nat,word: Nat,words: List[PointerWord],
                       before: HeaderPair[full,projected,owner,word],
                       empty: EmptyWords[projected,owner,words],
                       no_header: Eq[includes_offset(words,full_flags_offset()),False]) -> EmptyWords[full,owner,words]:
    match words,empty:
        case (Nil(),EmptyEnd()):
            return EmptyEnd()
        case (Cons(first,rest),EmptyWord(zero,more)):
            return EmptyWord(
                trans(before.other_same(owner)(first.offset)(and_left_false(first.offset==full_flags_offset(),owner==owner,
                        bor_left(first.offset==full_flags_offset(),includes_offset(rest,full_flags_offset()),no_header))),zero),
                paired_empty_words(full,projected,owner,word,rest,before,more,
                        bor_right(first.offset==full_flags_offset(),includes_offset(rest,full_flags_offset()),no_header)))


def pair_ordered_words(full: Memory,projected: Memory,owner: Nat,word: Nat,words: List[PointerWord],
                       before: HeaderPair[full,projected,owner,word],
                       no_header: Eq[includes_offset(words,full_flags_offset()),False]) -> HeaderPair[
    complete_words(full,owner,words),complete_words(projected,owner,words),owner,word]:
    match words:
        case Nil():
            return before
        case Cons(first,rest):
            return pair_ordered_words(put(full,At(owner,first.offset),0,Link(first.value)),
                put(projected,At(owner,first.offset),0,Link(first.value)),owner,word,rest,
                pair_same_write(full,projected,owner,word,owner,first.offset,Link(first.value),before,
                    and_left_false(full_flags_offset()==first.offset,owner==owner,
                        reverse_neq(first.offset,full_flags_offset(),
                            bor_left(first.offset==full_flags_offset(),includes_offset(rest,full_flags_offset()),no_header)))),
                bor_right(first.offset==full_flags_offset(),includes_offset(rest,full_flags_offset()),no_header))


def pair_finished_words(full: Memory,projected: Memory,owner: Nat,word: Nat,words: List[PointerWord],
                        before: HeaderPair[full,projected,owner,word],
                        no_header: Eq[includes_offset(words,full_flags_offset()),False]) -> HeaderPair[
    finish_words(full,owner,words),finish_words(projected,owner,words),owner,word]:
    return pair_same_write(complete_words(full,owner,words),complete_words(projected,owner,words),owner,word,
        owner,64,Link(Null()),pair_ordered_words(full,projected,owner,word,words,before,no_header),Refl())


def pair_retaining_writes(full: Memory,projected: Memory,owner: Nat,tuple_: Nat,count: Nat,word: Nat,
                          before: HeaderPair[full,projected,owner,word]) -> HeaderPair[
    captured(full,owner,tuple_,count),captured(projected,owner,tuple_,count),owner,word]:
    # The two concrete writes in the already proved ordinary retaining
    # model do not touch the distinguished header word.
    return pair_same_write(incremented(full,tuple_,count),incremented(projected,tuple_,count),owner,word,
        owner,64,Link(At(tuple_,0)),
        pair_same_write(full,projected,owner,word,tuple_,0,Count(nonneg(count)+nonneg(1)),before,Refl()),Refl())


def transport_pair(full: Memory,projected: Memory,new_full: Memory,new_projected: Memory,owner: Nat,word: Nat,
                   full_eq: Eq[full,new_full],projected_eq: Eq[projected,new_projected],
                   before: HeaderPair[full,projected,owner,word]) -> HeaderPair[new_full,new_projected,owner,word]:
    return subst(lambda p:HeaderPair[new_full,p,owner,word],projected_eq,
        subst(lambda f:HeaderPair[f,projected,owner,word],full_eq,before))


def pair_reached_prefix(w: World,full: Memory,projected: Memory,owner: Nat,tuple_: Nat,count: Nat,word: Nat,
                        words: List[PointerWord],before: HeaderPair[full,projected,owner,word],
                        no_header: Eq[includes_offset(words,full_flags_offset()),False],
                        full_reached: PrefixDone[w,full,owner,tuple_,words,count],
                        projected_reached: PrefixDone[w,projected,owner,tuple_,words,count]) -> HeaderPair[
    full_reached.post,projected_reached.post,owner,word]:
    # Both named actual reached memories have their existing exact model Eq.
    # Transport the derived relation, never assert whole-memory equality.
    return transport_pair(captured(finish_words(full,owner,words),owner,tuple_,count),
        captured(finish_words(projected,owner,words),owner,tuple_,count),full_reached.post,projected_reached.post,
        owner,word,
        sym(prefix_model(w,full,owner,tuple_,words,count,full_reached)),
        sym(prefix_model(w,projected,owner,tuple_,words,count,projected_reached)),
        pair_retaining_writes(finish_words(full,owner,words),finish_words(projected,owner,words),owner,tuple_,count,word,
            pair_finished_words(full,projected,owner,word,words,before,no_header)))
