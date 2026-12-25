"""Actual ordinary in-room candidate log append and count/query suffix.

One admitted stable carrier, the existing valid first/current log chunks,
valid initialized pointer/count cells, an in-room natural used count, and
exclusive ordinary execution. The selected owner is live and the log
storage is distinct from the managed objects whose frame is observed.
The recorded candidate is an observation, not a managed owning edge.

The source cut begins inside the already selected newly-tracked branch,
after the as-yet-unproved full header and branch transition. This proof
is not an inhabitant of the whole lexical CompletedTrackAction and does
not prove tracking registration, roots, markability, or global GC.
"""
from __future__ import annotations

from pcc.proof.arithmetic import zero_add
from pcc.proof.collector_refinement import and_false, differ, reads_count, reads_ptr, step, stores_count
from pcc.proof.described_copy import reads_number
from pcc.proof.memory import At, Count, Done, Global, Link, Memory, Ptr, World, cell, item, put, same_ptr, store
from pcc.proof.prelude import Eq, Refl, Tt, cong, sym, trans
from pcc.proof.root_transfer import put_away, put_here, stores_link
from pcc.proof.runtime import Nat, linear, nonneg, rewrite
from pcc.proof.tracking_count_note import actual_count_result, note_heap, note_heap_word, note_local_count, note_other_global, noted
from pcc.proof.tracking_young_note_source import (
    ordinary_count_log_suffix, selected_young_policy, young_capacity,
    young_current_offset, young_extent, young_items_start, young_log_note, young_used_offset,
)


def candidate_offset(k: Nat) -> Nat:
    return young_items_start()+k*8


def candidate_in_extent(k: Nat,below: Eq[k<young_capacity(),True]) -> Eq[
        candidate_offset(k)+8<=young_extent(),True]:
    return linear(below)


def next_count_in_capacity(k: Nat,below: Eq[k<young_capacity(),True]) -> Eq[k+1<=young_capacity(),True]:
    return linear(below)


def next_count_fits(k: Nat,below: Eq[k<young_capacity(),True]) -> Eq[
        nonneg(k)+nonneg(1)<=nonneg(9223372036854775807),True]:
    return linear(below)


def actual_capacity_guard(k: Nat,below: Eq[k<young_capacity(),True]) -> Eq[
        nonneg(k)<nonneg(young_capacity()),True]:
    return linear(below)


def actual_item_place(chunk: Nat,k: Nat) -> Eq[
        item(At(chunk,0),nonneg(young_items_start())+nonneg(k)*nonneg(8)),At(chunk,candidate_offset(k))]:
    return cong(lambda o: At(chunk,o),zero_add(candidate_offset(k)))


def used_before_candidate(chunk: Nat,k: Nat) -> Eq[
        same_ptr(At(chunk,young_used_offset()),At(chunk,candidate_offset(k))),False]:
    apart: Eq[young_used_offset()==candidate_offset(k),False] = differ(young_used_offset(),candidate_offset(k),lambda e:linear(e))
    return rewrite(apart,Refl())


def candidate_after_used(chunk: Nat,k: Nat) -> Eq[
        same_ptr(At(chunk,candidate_offset(k)),At(chunk,young_used_offset())),False]:
    apart: Eq[candidate_offset(k)==young_used_offset(),False] = differ(candidate_offset(k),young_used_offset(),lambda e:linear(e))
    return rewrite(apart,Refl())


def earlier_candidate_apart(chunk: Nat,j: Nat,k: Nat,earlier: Eq[j<k,True]) -> Eq[
        same_ptr(At(chunk,candidate_offset(j)),At(chunk,candidate_offset(k))),False]:
    apart: Eq[candidate_offset(j)==candidate_offset(k),False] = differ(candidate_offset(j),candidate_offset(k),lambda e:linear(earlier,e))
    return rewrite(apart,Refl())


def distinct_chunk_word(b: Nat,o: Nat,chunk: Nat,p: Nat,apart: Eq[b==chunk,False]) -> Eq[
        same_ptr(At(b,o),At(chunk,p)),False]:
    return rewrite(apart,and_false(o==p))


def written(m: Memory,chunk: Nat,k: Nat,owner: Nat) -> Memory:
    return put(m,At(chunk,candidate_offset(k)),0,Link(At(owner,0)))


def appended(m: Memory,chunk: Nat,k: Nat,owner: Nat) -> Memory:
    return put(written(m,chunk,k,owner),At(chunk,young_used_offset()),0,Count(nonneg(k)+nonneg(1)))


def writes_candidate(m: Memory,chunk: Nat,k: Nat,owner: Nat,old: Ptr,
        present: Eq[cell(m,At(chunk,candidate_offset(k)),0),Link(old)]) -> Eq[
        store(m,item(At(chunk,0),nonneg(young_items_start())+nonneg(k)*nonneg(8)),0,Link(At(owner,0))),
        Done(written(m,chunk,k,owner),Tt())]:
    return trans(cong(lambda p: store(m,p,0,Link(At(owner,0))),actual_item_place(chunk,k)),
        stores_link(m,At(chunk,candidate_offset(k)),old,At(owner,0),present))


def keeps_used_before_update(m: Memory,chunk: Nat,k: Nat,owner: Nat,
        present: Eq[cell(m,At(chunk,0),young_used_offset()),Count(nonneg(k))]) -> Eq[
        cell(written(m,chunk,k,owner),At(chunk,0),young_used_offset()),Count(nonneg(k))]:
    return trans(put_away(m,chunk,candidate_offset(k),Link(At(owner,0)),chunk,young_used_offset(),used_before_candidate(chunk,k)),present)


def actual_log_append(w: World,m: Memory,first: Nat,chunk: Nat,k: Nat,owner: Nat,old: Ptr,
        first_word: Eq[cell(m,Global(25),0),Link(At(first,0))],
        current_word: Eq[cell(m,At(first,0),young_current_offset()),Link(At(chunk,0))],
        used_word: Eq[cell(m,At(chunk,0),young_used_offset()),Count(nonneg(k))],
        candidate_word: Eq[cell(m,At(chunk,candidate_offset(k)),0),Link(old)],
        below: Eq[k<young_capacity(),True]) -> Eq[
        young_log_note(w,m,At(owner,0)),Done(appended(m,chunk,k,owner),Tt())]:
    return rewrite(reads_ptr(m,Global(25),0,At(first,0),first_word),
        rewrite(reads_ptr(m,At(first,0),young_current_offset(),At(chunk,0),current_word),
        rewrite(reads_count(m,At(chunk,0),young_used_offset(),nonneg(k),used_word),
        rewrite(actual_capacity_guard(k,below),
        rewrite(writes_candidate(m,chunk,k,owner,old,candidate_word),
        rewrite(stores_count(written(m,chunk,k,owner),At(chunk,0),young_used_offset(),nonneg(k),nonneg(k)+nonneg(1),
                keeps_used_before_update(m,chunk,k,owner,used_word)),Refl()))))))


def appended_candidate(m: Memory,chunk: Nat,k: Nat,owner: Nat) -> Eq[
        cell(appended(m,chunk,k,owner),At(chunk,candidate_offset(k)),0),Link(At(owner,0))]:
    return trans(put_away(written(m,chunk,k,owner),chunk,young_used_offset(),Count(nonneg(k)+nonneg(1)),
                         chunk,candidate_offset(k),candidate_after_used(chunk,k)),
                 put_here(m,chunk,candidate_offset(k),Link(At(owner,0))))


def appended_used(m: Memory,chunk: Nat,k: Nat,owner: Nat) -> Eq[
        cell(appended(m,chunk,k,owner),At(chunk,young_used_offset()),0),Count(nonneg(k)+nonneg(1))]:
    return put_here(written(m,chunk,k,owner),chunk,young_used_offset(),Count(nonneg(k)+nonneg(1)))


def preserves_earlier(m: Memory,chunk: Nat,j: Nat,k: Nat,owner: Nat,earlier: Eq[j<k,True]) -> Eq[
        cell(appended(m,chunk,k,owner),At(chunk,candidate_offset(j)),0),cell(m,At(chunk,candidate_offset(j)),0)]:
    return trans(put_away(written(m,chunk,k,owner),chunk,young_used_offset(),Count(nonneg(k)+nonneg(1)),
                         chunk,candidate_offset(j),candidate_after_used(chunk,j)),
                 put_away(m,chunk,candidate_offset(k),Link(At(owner,0)),chunk,candidate_offset(j),
                         earlier_candidate_apart(chunk,j,k,earlier)))


def preserves_distinct_block(m: Memory,chunk: Nat,k: Nat,owner: Nat,b: Nat,o: Nat,apart: Eq[b==chunk,False]) -> Eq[
        cell(appended(m,chunk,k,owner),At(b,o),0),cell(m,At(b,o),0)]:
    return trans(put_away(written(m,chunk,k,owner),chunk,young_used_offset(),Count(nonneg(k)+nonneg(1)),
                         b,o,distinct_chunk_word(b,o,chunk,young_used_offset(),apart)),
                 put_away(m,chunk,candidate_offset(k),Link(At(owner,0)),b,o,
                         distinct_chunk_word(b,o,chunk,candidate_offset(k),apart)))


def appended_global(m: Memory,chunk: Nat,k: Nat,owner: Nat,s: Nat) -> Eq[
        cell(appended(m,chunk,k,owner),Global(s),0),cell(m,Global(s),0)]:
    return Refl()


def appended_next(m: Memory,chunk: Nat,k: Nat,owner: Nat) -> Eq[appended(m,chunk,k,owner).next,m.next]:
    return Refl()


# -- exact composition in the selected actual caller cut --


def combined(m: Memory,d: Nat,chunk: Nat,k: Nat,owner: Nat) -> Memory:
    return appended(noted(m,d),chunk,k,owner)


def after_count_log_first(m: Memory,d: Nat,first: Nat,
        before: Eq[cell(m,Global(25),0),Link(At(first,0))]) -> Eq[
        cell(noted(m,d),Global(25),0),Link(At(first,0))]:
    return trans(note_other_global(m,d,25,Refl()),before)


def count_preserves_at_word(m: Memory,d: Nat,b: Nat,o: Nat) -> Eq[
        cell(noted(m,d),At(b,o),0),cell(m,At(b,o),0)]:
    left: Eq[cell(noted(m,d),At(b,o),0),cell(noted(m,d),At(b,0),o)] = cong(
        lambda p: cell(noted(m,d),At(b,p),0),sym(zero_add(o)))
    right: Eq[cell(m,At(b,0),o),cell(m,At(b,o),0)] = cong(lambda p: cell(m,At(b,p),0),zero_add(o))
    return trans(left,trans(note_heap_word(m,d,b,o),right))


def after_count_log_current(m: Memory,d: Nat,first: Nat,chunk: Nat,
        before: Eq[cell(m,At(first,0),young_current_offset()),Link(At(chunk,0))]) -> Eq[
        cell(noted(m,d),At(first,0),young_current_offset()),Link(At(chunk,0))]:
    return trans(note_heap_word(m,d,first,young_current_offset()),before)


def after_count_log_used(m: Memory,d: Nat,chunk: Nat,k: Nat,
        before: Eq[cell(m,At(chunk,0),young_used_offset()),Count(nonneg(k))]) -> Eq[
        cell(noted(m,d),At(chunk,0),young_used_offset()),Count(nonneg(k))]:
    return trans(note_heap_word(m,d,chunk,young_used_offset()),before)


def after_count_log_candidate(m: Memory,d: Nat,chunk: Nat,k: Nat,old: Ptr,
        before: Eq[cell(m,At(chunk,candidate_offset(k)),0),Link(old)]) -> Eq[
        cell(noted(m,d),At(chunk,candidate_offset(k)),0),Link(old)]:
    return trans(count_preserves_at_word(m,d,chunk,candidate_offset(k)),before)


def after_count_young_policy(m: Memory,d: Nat,
        before: Eq[cell(m,Global(26),0),Count(nonneg(selected_young_policy()))]) -> Eq[
        cell(noted(m,d),Global(26),0),Count(nonneg(selected_young_policy()))]:
    return trans(note_other_global(m,d,26,Refl()),before)


def actual_count_log_suffix(w: World,m: Memory,d: Nat,first: Nat,chunk: Nat,k: Nat,owner: Nat,old: Ptr,
        count_below: Eq[d<63,True], count_word: Eq[cell(m,Global(23),0),Count(nonneg(d))],
        policy_word: Eq[cell(m,Global(26),0),Count(nonneg(selected_young_policy()))],
        first_word: Eq[cell(m,Global(25),0),Link(At(first,0))],
        current_word: Eq[cell(m,At(first,0),young_current_offset()),Link(At(chunk,0))],
        used_word: Eq[cell(m,At(chunk,0),young_used_offset()),Count(nonneg(k))],
        candidate_word: Eq[cell(m,At(chunk,candidate_offset(k)),0),Link(old)],
        log_below: Eq[k<young_capacity(),True]) -> Eq[
        ordinary_count_log_suffix(w,m,At(owner,0)),Done(combined(m,d,chunk,k,owner),Tt())]:
    n = noted(m,d)
    log_run = actual_log_append(w,n,first,chunk,k,owner,old,
        after_count_log_first(m,d,first,first_word),after_count_log_current(m,d,first,chunk,current_word),
        after_count_log_used(m,d,chunk,k,used_word),after_count_log_candidate(m,d,chunk,k,old,candidate_word),log_below)
    return step(actual_count_result(w,m,d,count_below,count_word),
        step(reads_number(n,Global(26),0,nonneg(selected_young_policy()),after_count_young_policy(m,d,policy_word)),
            step(step(log_run,Refl()),Refl())))


def combined_candidate(m: Memory,d: Nat,chunk: Nat,k: Nat,owner: Nat) -> Eq[
        cell(combined(m,d,chunk,k,owner),At(chunk,candidate_offset(k)),0),Link(At(owner,0))]:
    return appended_candidate(noted(m,d),chunk,k,owner)


def combined_used(m: Memory,d: Nat,chunk: Nat,k: Nat,owner: Nat) -> Eq[
        cell(combined(m,d,chunk,k,owner),At(chunk,young_used_offset()),0),Count(nonneg(k)+nonneg(1))]:
    return appended_used(noted(m,d),chunk,k,owner)


def combined_local_count(m: Memory,d: Nat,chunk: Nat,k: Nat,owner: Nat) -> Eq[
        cell(combined(m,d,chunk,k,owner),Global(23),0),Count(nonneg(d)+nonneg(1))]:
    return trans(appended_global(noted(m,d),chunk,k,owner,23),note_local_count(m,d))


def combined_other_global(m: Memory,d: Nat,chunk: Nat,k: Nat,owner: Nat,s: Nat,apart: Eq[s==23,False]) -> Eq[
        cell(combined(m,d,chunk,k,owner),Global(s),0),cell(m,Global(s),0)]:
    return trans(appended_global(noted(m,d),chunk,k,owner,s),note_other_global(m,d,s,apart))


def combined_other_block(m: Memory,d: Nat,chunk: Nat,k: Nat,owner: Nat,b: Nat,o: Nat,apart: Eq[b==chunk,False]) -> Eq[
        cell(combined(m,d,chunk,k,owner),At(b,o),0),cell(m,At(b,o),0)]:
    return trans(preserves_distinct_block(noted(m,d),chunk,k,owner,b,o,apart),
        count_preserves_at_word(m,d,b,o))


def combined_earlier(m: Memory,d: Nat,chunk: Nat,j: Nat,k: Nat,owner: Nat,earlier: Eq[j<k,True]) -> Eq[
        cell(combined(m,d,chunk,k,owner),At(chunk,candidate_offset(j)),0),cell(m,At(chunk,candidate_offset(j)),0)]:
    return trans(preserves_earlier(noted(m,d),chunk,j,k,owner,earlier),
        count_preserves_at_word(m,d,chunk,candidate_offset(j)))


def combined_next(m: Memory,d: Nat,chunk: Nat,k: Nat,owner: Nat) -> Eq[combined(m,d,chunk,k,owner).next,m.next]:
    return Refl()
