"""Positive ordinary FUNC registration from the actual B2 lexical cut.

Stable current carrier throughout one exclusive operation. The inputs
below name only initialized prestate words, ranges and storage separation.
The source chooses flag mode, returns the OLD full word from its successful CAS and
executes its existing count/query/log suffix. Its action and poststate
are derived. This does not yet prove the named constructor return with
all heap frames, concurrent behavior, a materialized census or collection.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_refinement import reads_ptr, step, stores_count
from pcc.proof.described_copy import reads_number
from pcc.proof.full_func_header_alloc import bit_present
from pcc.proof.full_func_header_alloc_source import full_flags_offset, full_tracked_mask
from pcc.proof.full_func_lexical_ownership import FullOwnedLexical
from pcc.proof.full_header_prefix_frames import reverse_neq
from pcc.proof.func_capture_words import PointerWord
from pcc.proof.heap_safety import Heap
from pcc.proof.integer import pos
from pcc.proof.memory import At, Cell, Count, Done, Global, Link, Memory, Ptr, World, cell, put
from pcc.proof.numbers import division_unique
from pcc.proof.ordinary_func_tracking_source import (
    flag_only_tracking, full_with_tracking, ordinary_or_previous, ordinary_positive_func_track,
)
from pcc.proof.prelude import And, Both, Eq, List, Refl, Tt, cong, trans
from pcc.proof.root_transfer import put_away, put_here
from pcc.proof.runtime import Data, Fn, Nat, Pi, linear, nonneg, rewrite
from pcc.proof.tracking_young_note import (
    actual_count_log_suffix, candidate_offset, combined, combined_candidate, combined_local_count,
    combined_other_block, combined_used, distinct_chunk_word,
)
from pcc.proof.tracking_young_note_source import (
    ordinary_count_log_suffix, selected_young_policy, young_capacity, young_current_offset, young_used_offset,
)


class OrdinaryInput[m: Memory,owner: Nat,d: Nat,first: Nat,chunk: Nat,k: Nat,old: Ptr](Data):
    """Only observations of the initialized ordinary prestate; no run result."""
    pass


@dataclass(frozen=True)
class WithOrdinaryWords[m: Memory,owner: Nat,d: Nat,first: Nat,chunk: Nat,k: Nat,old: Ptr](
        OrdinaryInput[m,owner,d,first,chunk,k,old]):
    mode: Eq[cell(m,Global(25),0),Count(nonneg(1))]
    material: Eq[cell(m,Global(26),0),Count(nonneg(0))]
    policy: Eq[cell(m,Global(24),0),Count(nonneg(selected_young_policy()))]
    count: Eq[cell(m,Global(21),0),Count(nonneg(d))]
    local_room: Eq[d<63,True]
    first_word: Eq[cell(m,Global(23),0),Link(At(first,0))]
    current_word: Eq[cell(m,At(first,0),young_current_offset()),Link(At(chunk,0))]
    used_word: Eq[cell(m,At(chunk,0),young_used_offset()),Count(nonneg(k))]
    candidate_word: Eq[cell(m,At(chunk,candidate_offset(k)),0),Link(old)]
    log_room: Eq[k<young_capacity(),True]
    first_apart: Eq[first==owner,False]
    chunk_apart: Eq[chunk==owner,False]


def new_word_value() -> Eq[full_with_tracking(0),131074]:
    return Refl()


def selected_word_bits(word: Nat, exact: Eq[word,full_with_tracking(0)]) -> Eq[
        bit_present(word,full_tracked_mask()) and bit_present(word,selected_young_policy()) and word<=2147483647,True]:
    # Keep the dividend and its quotients symbolic. The same closed word
    # follows from exact (the already proved full-word result), not from
    # assuming either bit. Division by two would otherwise require tens
    # of thousands of reductions of the checker's unary quotient.
    low: Eq[word//2,65537] = division_unique(word,2,65537,0,exact,Refl(),Refl()).left
    low_one: Eq[(word//2)%2,1] = division_unique(word//2,2,32768,1,low,Refl(),Refl()).right
    high: Eq[word//131072,1] = division_unique(word,131072,1,2,exact,Refl(),Refl()).left
    high_one: Eq[(word//131072)%2,1] = division_unique(word//131072,2,0,1,high,Refl(),Refl()).right
    fits: Eq[word<=2147483647,True] = linear(exact)
    return rewrite(low_one,rewrite(high_one,rewrite(fits,Refl())))


def tracked_and_young_fit() -> Pi[Nat,lambda word: Fn[Eq[word,full_with_tracking(0)],Eq[
        bit_present(word,full_tracked_mask()) and bit_present(word,selected_young_policy()) and word<=2147483647,True]]]:
    # Equality transport of the original concrete assertion: any word
    # equal to the actual selected literal has its two bits and fits.
    # There is no additional precondition on an admitted execution.
    return lambda word:lambda exact:selected_word_bits(word,exact)


def headed(m: Memory,owner: Nat) -> Memory:
    return put(m,At(owner,full_flags_offset()),0,Count(nonneg(full_with_tracking(0))))


def ordinary_mode(w: World,m: Memory,
        flag: Eq[cell(m,Global(25),0),Count(nonneg(1))],
        material: Eq[cell(m,Global(26),0),Count(nonneg(0))]) -> Eq[
        flag_only_tracking(w,m),Done(m,nonneg(1))]:
    return step(reads_number(m,Global(25),0,nonneg(1),flag),
        step(reads_number(m,Global(26),0,nonneg(0),material),Refl()))


def or_returns_zero(w: World,m: Memory,owner: Nat,
        fresh: Eq[cell(m,At(owner,full_flags_offset()),0),Count(nonneg(0))]) -> Eq[
        ordinary_or_previous(w,m,At(owner,0),nonneg(selected_young_policy())),Done(headed(m,owner),nonneg(0))]:
    return step(reads_number(m,At(owner,0),full_flags_offset(),nonneg(0),fresh),
        step(stores_count(m,At(owner,0),full_flags_offset(),nonneg(0),nonneg(full_with_tracking(0)),fresh),Refl()))


def header_away(m: Memory,owner: Nat,b: Nat,o: Nat,apart: Eq[b==owner,False]) -> Eq[
        cell(headed(m,owner),At(b,o),0),cell(m,At(b,o),0)]:
    return put_away(m,owner,full_flags_offset(),Count(nonneg(full_with_tracking(0))),b,o,
        distinct_chunk_word(b,o,owner,full_flags_offset(),apart))


def registered(m: Memory,owner: Nat,d: Nat,chunk: Nat,k: Nat) -> Memory:
    return combined(headed(m,owner),d,chunk,k,owner)


def suffix_after_header(w: World,m: Memory,owner: Nat,d: Nat,first: Nat,chunk: Nat,k: Nat,old: Ptr,
        before: OrdinaryInput[m,owner,d,first,chunk,k,old]) -> Eq[
        ordinary_count_log_suffix(w,headed(m,owner),At(owner,0)),Done(registered(m,owner,d,chunk,k),Tt())]:
    return actual_count_log_suffix(w,headed(m,owner),d,first,chunk,k,owner,old,
        before.local_room,before.count,before.policy,before.first_word,
        trans(header_away(m,owner,first,young_current_offset(),before.first_apart),before.current_word),
        trans(header_away(m,owner,chunk,young_used_offset(),before.chunk_apart),before.used_word),
        trans(header_away(m,owner,chunk,candidate_offset(k),before.chunk_apart),before.candidate_word),
        before.log_room)


def actual_registration(w: World,m: Memory,owner: Nat,d: Nat,first: Nat,chunk: Nat,k: Nat,old: Ptr,
        fresh: Eq[cell(m,At(owner,full_flags_offset()),0),Count(nonneg(0))],
        before: OrdinaryInput[m,owner,d,first,chunk,k,old]) -> Eq[
        ordinary_positive_func_track(w,m,At(owner,0)),Done(registered(m,owner,d,chunk,k),Tt())]:
    # A heap block is neither the distinguished image symbol, a tagged
    # value nor null. The existing first chunk short-circuits admission.
    # The newly-tracked test reduces on the OLD zero returned by the successful CAS.
    return step(reads_ptr(m,Global(23),0,At(first,0),before.first_word),
        step(ordinary_mode(w,m,before.mode,before.material),
        step(reads_number(m,Global(24),0,nonneg(selected_young_policy()),before.policy),
        step(or_returns_zero(w,m,owner,fresh),
        step(step(suffix_after_header(w,m,owner,d,first,chunk,k,old,before),Refl()),Refl())))))


def registered_header(m: Memory,owner: Nat,d: Nat,chunk: Nat,k: Nat,
        apart: Eq[chunk==owner,False]) -> Eq[
        cell(registered(m,owner,d,chunk,k),At(owner,full_flags_offset()),0),Count(nonneg(131074))]:
    return trans(combined_other_block(headed(m,owner),d,chunk,k,owner,owner,full_flags_offset(),
            reverse_neq(chunk,owner,apart)),
        put_here(m,owner,full_flags_offset(),Count(nonneg(full_with_tracking(0)))))


def numeric_cell(c: Cell) -> Nat:
    match c:
        case Count(value):
            return pos(value)
        case _:
            return 0


def registered_observation(m: Memory,owner: Nat,d: Nat,chunk: Nat,k: Nat) -> Nat:
    return numeric_cell(cell(registered(m,owner,d,chunk,k),At(owner,full_flags_offset()),0))


def registered_header_semantics(m: Memory,owner: Nat,d: Nat,chunk: Nat,k: Nat,
        apart: Eq[chunk==owner,False]) -> Eq[
        bit_present(registered_observation(m,owner,d,chunk,k),full_tracked_mask()) and
        bit_present(registered_observation(m,owner,d,chunk,k),selected_young_policy()) and
        registered_observation(m,owner,d,chunk,k)<=2147483647,True]:
    # Obtain the sole equality witness from the unchanged registered
    # header lemma, then apply the unchanged mathematical bit predicates
    # to the actual resulting observation. No new execution premise.
    exact: Eq[registered_observation(m,owner,d,chunk,k),full_with_tracking(0)] = cong(
        numeric_cell,registered_header(m,owner,d,chunk,k,apart))
    return tracked_and_young_fit()(registered_observation(m,owner,d,chunk,k))(exact)


def recorded_words(m: Memory,owner: Nat,d: Nat,chunk: Nat,k: Nat) -> And[
        Eq[cell(registered(m,owner,d,chunk,k),Global(21),0),Count(nonneg(d)+nonneg(1))],
        And[Eq[cell(registered(m,owner,d,chunk,k),At(chunk,0),young_used_offset()),Count(nonneg(k)+nonneg(1))],
            Eq[cell(registered(m,owner,d,chunk,k),At(chunk,candidate_offset(k)),0),Link(At(owner,0))]]]:
    return Both(combined_local_count(headed(m,owner),d,chunk,k,owner),
        Both(combined_used(headed(m,owner),d,chunk,k,owner),
             combined_candidate(headed(m,owner),d,chunk,k,owner)))


def after_actual_owned_cut(w: World,h: Host,m: Memory,n: Memory,entry: Ptr,tuple_: Nat,name: Ptr,
        heap: Heap,words: List[PointerWord],cut: FullOwnedLexical[w,h,m,n,entry,tuple_,name,heap,words],
        d: Nat,first: Nat,chunk: Nat,k: Nat,old: Ptr,
        before: OrdinaryInput[cut.pair.full.reached.post,n.next,d,first,chunk,k,old]) -> Eq[
        ordinary_positive_func_track(w,cut.pair.full.reached.post,At(n.next,0)),
        Done(registered(cut.pair.full.reached.post,n.next,d,chunk,k),Tt())]:
    # Same successful source state/object as B2. Numeric zero is an
    # existing proved observation, NOT a new input or a low-bit inference.
    return actual_registration(w,cut.pair.full.reached.post,n.next,d,first,chunk,k,old,
        cut.full_to_owned.numeric_word,before)
