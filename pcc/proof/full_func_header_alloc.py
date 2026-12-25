"""Ordinary successful FUNC allocation in a selected full-word source view.

The physical fresh cell, preallocation gate, stable ordinary successful
publication and payload-preservation premises are precisely those of the
prior actual allocation theorem. The actual source caller supplies a zero
flag word; we derive its full numeric i32 initialization, not infer it
from the projected flags. The actual numeric representation of the one
selected header word is related to the existing semantic object-header
representation. No arbitrary full word, constructor prefix, tracking,
concurrent or complete collector claim is supplied here.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collector_counted_alloc import blank, blank_word, clears, has_room, writes_zero
from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_refinement import reads_ptr
from pcc.proof.described_copy import reads_number
from pcc.proof.fixed_func_alloc import after_count, after_tag, allocates, flags_were_zero, headed, header_flags, tag_was_zero
from pcc.proof.fixed_func_alloc_source import func_initial_flags, ordinary_func_alloc
from pcc.proof.full_func_header_alloc_source import (
    full_deallocating_mask, full_flags_offset, full_immortal_mask, full_tracked_mask, ordinary_full_func_alloc,
)
from pcc.proof.memory import At, Bits, Count, Done, Flags, Global, Link, Memory, Null, State, World, cell, put, same_ptr
from pcc.proof.prelude import Eq, Refl, cong, sym, trans
from pcc.proof.root_transfer import disabled, put_away, put_here
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, nonneg, rewrite


def semantic_header_masks() -> Eq[
        full_immortal_mask()==1 and full_tracked_mask()==2 and full_deallocating_mask()==524288,True]:
    return Refl()


def bit_present(word: Nat,one_bit_mask: Nat) -> Bool:
    # Mathematical bit observation for the positive one-hot source masks.
    if one_bit_mask==0:
        return False
    return (word//one_bit_mask)%2==1


def project_header(word: Nat) -> Flags:
    # Actual existing object-header semantic field map. This is not the
    # literal low seven bits, nor a projection of a collector node word.
    return Bits(bit_present(word,full_immortal_mask()),
                bit_present(word,full_tracked_mask()),
                bit_present(word,full_deallocating_mask()),False,False,False,False)


def projection_zero() -> Eq[project_header(0),disabled()]:
    return Refl()


def actual_initial_word() -> Eq[func_initial_flags(),0]:
    return Refl()


def selected_word_fits_i32() -> Eq[func_initial_flags()<=2147483647,True]:
    return Refl()


def full_headed(n: Memory) -> Memory:
    return put(after_tag(n),At(n.next,0),full_flags_offset(),Count(nonneg(func_initial_flags())))


def full_allocates(w: World, h: Host, m: Memory, n: Memory,
              gate_result: Eq[h.gate(m),n],
              room: Eq[w.room(n.next),True],
              no_log: Eq[n.globals(16),Count(nonneg(0))],
              frozen: Eq[n.globals(17),Count(nonneg(1))],
              no_debug: Eq[n.globals(18),Count(nonneg(0))],
              no_retired: Eq[n.globals(19),Link(Null())],
              published: Eq[h.publish(At(n.next,0)),nonneg(1)]) -> Eq[
                  ordinary_full_func_alloc(w,h,m),Done(full_headed(n),At(n.next,0))]:
    return rewrite(gate_result,
        rewrite(reads_number(n,Global(16),0,nonneg(0),no_log),
        rewrite(reads_number(n,Global(17),0,nonneg(1),frozen),
        rewrite(has_room(w,n,96,room),
        rewrite(clears(n,96,Refl()),
        rewrite(writes_zero(blank(n,96),n.next,0,Count(nonneg(1)),blank_word(n,96,0,Refl())),
        rewrite(writes_zero(after_count(n),n.next,8,Count(nonneg(9)),tag_was_zero(n)),
        rewrite(writes_zero(after_tag(n),n.next,full_flags_offset(),Count(nonneg(func_initial_flags())),flags_were_zero(n)),
        rewrite(reads_number(full_headed(n),Global(18),0,nonneg(0),no_debug),
        rewrite(published,
        rewrite(reads_ptr(full_headed(n),Global(19),0,Null(),no_retired),
        rewrite(reads_number(full_headed(n),Global(16),0,nonneg(0),no_log),Refl()))))))))))))


def full_initialized_word(n: Memory) -> Eq[cell(full_headed(n),At(n.next,full_flags_offset()),0),Count(nonneg(0))]:
    return put_here(after_tag(n),n.next,full_flags_offset(),Count(nonneg(func_initial_flags())))


def projected_initialized_word(n: Memory) -> Eq[cell(headed(n),At(n.next,full_flags_offset()),0),State(project_header(0))]:
    return trans(header_flags(n),cong(lambda flags: State(flags),sym(projection_zero())))


def full_nonheader(n: Memory,b: Nat,o: Nat,apart: Eq[same_ptr(At(b,o),At(n.next,full_flags_offset())),False]) -> Eq[
        cell(full_headed(n),At(b,o),0),cell(headed(n),At(b,o),0)]:
    # Both exact source models share the same actual preceding header state;
    # neither of the two representations changes any other modeled word.
    return trans(put_away(after_tag(n),n.next,full_flags_offset(),Count(nonneg(func_initial_flags())),b,o,apart),
                 sym(put_away(after_tag(n),n.next,full_flags_offset(),State(disabled()),b,o,apart)))


def full_global(n: Memory,s: Nat) -> Eq[full_headed(n).globals(s),headed(n).globals(s)]:
    return Refl()


def full_frontier(n: Memory) -> Eq[full_headed(n).next,headed(n).next]:
    return Refl()


class HeaderPair[full: Memory,projected: Memory,owner: Nat,word: Nat](Data):
    """Pointwise representation relation, not equality of whole memories."""
    pass


@dataclass(frozen=True)
class PairedHeader[full: Memory,projected: Memory,owner: Nat,word: Nat](HeaderPair[full,projected,owner,word]):
    numeric_word: Eq[cell(full,At(owner,full_flags_offset()),0),Count(nonneg(word))]
    semantic_word: Eq[cell(projected,At(owner,full_flags_offset()),0),State(project_header(word))]
    signed_bound: Eq[word<=2147483647,True]
    other_same: Pi[Nat,lambda b: Pi[Nat,lambda o: Fn[
        Eq[same_ptr(At(b,o),At(owner,full_flags_offset())),False],
        Eq[cell(full,At(b,o),0),cell(projected,At(b,o),0)]]]]
    globals_same: Pi[Nat,lambda s: Eq[full.globals(s),projected.globals(s)]]
    next_same: Eq[full.next,projected.next]


def initial_header_pair(n: Memory) -> HeaderPair[full_headed(n),headed(n),n.next,0]:
    return PairedHeader(full_initialized_word(n),projected_initialized_word(n),selected_word_fits_i32(),
        lambda b:lambda o:lambda apart:full_nonheader(n,b,o,apart),
        lambda s:full_global(n,s),full_frontier(n))


class FullAllocationPair[w: World,h: Host,m: Memory,n: Memory](Data):
    """Both exact source runs with their distinguished representation relation."""
    pass


@dataclass(frozen=True)
class AllocatedFullPair[w: World,h: Host,m: Memory,n: Memory](FullAllocationPair[w,h,m,n]):
    full_execution: Eq[ordinary_full_func_alloc(w,h,m),Done(full_headed(n),At(n.next,0))]
    projected_execution: Eq[ordinary_func_alloc(w,h,m),Done(headed(n),At(n.next,0))]
    relation: HeaderPair[full_headed(n),headed(n),n.next,0]


def actual_full_allocation_pair(w: World, h: Host, m: Memory, n: Memory,
              gate_result: Eq[h.gate(m),n],
              room: Eq[w.room(n.next),True],
              no_log: Eq[n.globals(16),Count(nonneg(0))],
              frozen: Eq[n.globals(17),Count(nonneg(1))],
              no_debug: Eq[n.globals(18),Count(nonneg(0))],
              no_retired: Eq[n.globals(19),Link(Null())],
              published: Eq[h.publish(At(n.next,0)),nonneg(1)]) -> FullAllocationPair[w,h,m,n]:
    return AllocatedFullPair(full_allocates(w,h,m,n,gate_result,room,no_log,frozen,no_debug,no_retired,published),
        allocates(w,h,m,n,gate_result,room,no_log,frozen,no_debug,no_retired,published),initial_header_pair(n))
