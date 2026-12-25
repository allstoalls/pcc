"""Compose the proved completed cache mutation with existing Handles.

A finite one-edit roster zipper supplies explicit distinctness, root values,
old active list topology and valid node storage. The exact source poststate's
word preservation reconstructs the collector's existing Handles invariant;
new root coverage, ordering and concurrent observation remain premises.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_roots import Handle, Handles, Names, NoHandle, Vacant
from pcc.proof.memory import At, Count, Done, Global, Link, Memory, Null, Ptr, World, cell, same_ptr
from pcc.proof.prelude import And, Both, Cons, Eq, List, Maybe, Nil, Nothing, Refl, Tt, trans
from pcc.proof.runtime import Bool, Data, Nat, nonneg
from pcc.proof.scheduler_roster_source import pcc_gc_scheduler_root_register_handle, pcc_gc_scheduler_root_unregister_handle
from pcc.proof.scheduler_roster import (
    OtherWords, registered, registered_other, registered_link,
    unregistered, unregistered_other, unregistered_link,
    registered_head_unchanged, unregistered_head_unchanged, request_word,
    register_result, unregister_result, register_then_unregister, roundtrip, roundtrip_result,
)


# The old linked chain may contain any number of non-target prefix and suffix
# nodes. A RosterEdit is a finite zipper with exactly one edit when edited is
# True. Disjointness of their node/slot words from the two mutated words is
# explicit. This supplies (rather than re-proves) the existing Handles walker
# invariant; no assertion that all roots were registered is hidden here.
class RootWord[k: Layout, m: Memory, h: Nat, slot: Ptr, item: Maybe[Nat]](Data):
    pass


@dataclass(frozen=True)
class NoSlot[k: Layout, m: Memory, h: Nat](RootWord[k, m, h, Null(), Nothing()]):
    pass


@dataclass(frozen=True)
class RealSlot[k: Layout, m: Memory, h: Nat, c: Nat, o: Nat, item: Maybe[Nat]](RootWord[k, m, h, At(c, o), item]):
    q: Ptr
    outside: Eq[k.is_node(c), False]
    word: Eq[m.heap(c)(o), Link(q)]
    names: Names[q, item]
    away0: Eq[same_ptr(At(c, o), At(h, 0)), False]
    away24: Eq[same_ptr(At(c, o), At(h, 24)), False]


class RosterEdit[k: Layout, m: Memory, p: Ptr, h: Nat, old_slot: Ptr, new_slot: Ptr,
                before: List[Maybe[Nat]], after: List[Maybe[Nat]], edited: Bool](Data):
    pass


@dataclass(frozen=True)
class EndRoster[k: Layout, m: Memory, h: Nat, old_slot: Ptr, new_slot: Ptr](
        RosterEdit[k, m, Null(), h, old_slot, new_slot, Nil(), Nil(), False]):
    pass


@dataclass(frozen=True)
class KeepNode[k: Layout, m: Memory, b: Nat, h: Nat, old_slot: Ptr, new_slot: Ptr,
               first: Maybe[Nat], rest: List[Maybe[Nat]], newer: List[Maybe[Nat]], edited: Bool](
        RosterEdit[k, m, At(b, 0), h, old_slot, new_slot, Cons(first, rest), Cons(first, newer), edited]):
    slot: Ptr
    next: Ptr
    apart: Eq[k.is_node(b), False]
    away: Eq[b==h, False]
    has_slot: Eq[m.heap(b)(0), Link(slot)]
    has_next: Eq[m.heap(b)(8), Link(next)]
    value: RootWord[k, m, h, slot, first]
    more: RosterEdit[k, m, next, h, old_slot, new_slot, rest, newer, edited]


@dataclass(frozen=True)
class EditNode[k: Layout, m: Memory, h: Nat, old_slot: Ptr, new_slot: Ptr, old: Maybe[Nat], new: Maybe[Nat],
               rest: List[Maybe[Nat]]](RosterEdit[k, m, At(h, 0), h, old_slot, new_slot, Cons(old, rest), Cons(new, rest), True]):
    next: Ptr
    apart: Eq[k.is_node(h), False]
    has_slot: Eq[m.heap(h)(0), Link(old_slot)]
    has_next: Eq[m.heap(h)(8), Link(next)]
    old_value: RootWord[k, m, h, old_slot, old]
    new_value: RootWord[k, m, h, new_slot, new]
    more: RosterEdit[k, m, next, h, old_slot, new_slot, rest, rest, False]


def make_handle(k: Layout, m: Memory, b: Nat, h: Nat, slot: Ptr, next: Ptr,
                first: Maybe[Nat], rest: List[Maybe[Nat]], apart: Eq[k.is_node(b), False],
                has_slot: Eq[m.heap(b)(0), Link(slot)], has_next: Eq[m.heap(b)(8), Link(next)],
                value: RootWord[k, m, h, slot, first], more: Handles[k, m, next, rest]) -> Handles[k, m, At(b, 0), Cons(first, rest)]:
    match slot, first, value:
        case (Null(), Nothing(), NoSlot()):
            return Vacant(next, apart, has_slot, has_next, more)
        case (At(c, o), _, RealSlot(q, outside, word, names, _, _)):
            return Handle(c, o, q, next, apart, has_slot, has_next, outside, word, names, more)


def old_roster(k: Layout, m: Memory, p: Ptr, h: Nat, old_slot: Ptr, new_slot: Ptr,
               before: List[Maybe[Nat]], after: List[Maybe[Nat]], edited: Bool,
               path: RosterEdit[k, m, p, h, old_slot, new_slot, before, after, edited]) -> Handles[k, m, p, before]:
    match p, before, after, path:
        case (Null(), Nil(), Nil(), EndRoster()):
            return NoHandle()
        case (At(b, 0), Cons(first, rest), Cons(_, newer), KeepNode(slot, next, apart, _, has_slot, has_next, value, more)):
            return make_handle(k, m, b, h, slot, next, first, rest, apart, has_slot, has_next, value,
                               old_roster(k, m, next, h, old_slot, new_slot, rest, newer, edited, more))
        case (At(_, 0), Cons(old, rest), Cons(_, _), EditNode(next, apart, has_slot, has_next, old_value, _, more)):
            return make_handle(k, m, h, h, old_slot, next, old, rest, apart, has_slot, has_next, old_value,
                               old_roster(k, m, next, h, old_slot, new_slot, rest, rest, False, more))


def lifted_word(k: Layout, m: Memory, after: Memory, h: Nat, slot: Ptr, item: Maybe[Nat],
                value: RootWord[k, m, h, slot, item], kept: OtherWords(m, after, h)) -> RootWord[k, after, h, slot, item]:
    match slot, item, value:
        case (Null(), Nothing(), NoSlot()):
            return NoSlot()
        case (At(c, o), _, RealSlot(q, outside, word, names, away0, away24)):
            return RealSlot(q, outside, trans(kept(c)(o)(away0)(away24), word), names, away0, away24)


def inverse_path(k: Layout, m: Memory, after_mem: Memory, p: Ptr, h: Nat, old_slot: Ptr, new_slot: Ptr,
                 before: List[Maybe[Nat]], after: List[Maybe[Nat]], edited: Bool,
                 path: RosterEdit[k, m, p, h, old_slot, new_slot, before, after, edited],
                 kept: OtherWords(m, after_mem, h), target: Eq[after_mem.heap(h)(0), Link(new_slot)]) -> RosterEdit[
        k, after_mem, p, h, new_slot, old_slot, after, before, edited]:
    match p, before, after, path:
        case (Null(), Nil(), Nil(), EndRoster()):
            return EndRoster()
        case (At(b, 0), Cons(first, rest), Cons(_, newer), KeepNode(slot, next, apart, away, has_slot, has_next, value, more)):
            return KeepNode(slot, next, apart, away,
                trans(kept(b)(0)(away)(Refl()), has_slot), trans(kept(b)(8)(Refl())(Refl()), has_next),
                lifted_word(k, m, after_mem, h, slot, first, value, kept),
                inverse_path(k, m, after_mem, next, h, old_slot, new_slot, rest, newer, edited, more, kept, target))
        case (At(_, 0), Cons(old, rest), Cons(new, _), EditNode(next, apart, _, has_next, old_value, new_value, more)):
            return EditNode(next, apart, target, trans(kept(h)(8)(Refl())(Refl()), has_next),
                lifted_word(k, m, after_mem, h, new_slot, new, new_value, kept),
                lifted_word(k, m, after_mem, h, old_slot, old, old_value, kept),
                inverse_path(k, m, after_mem, next, h, old_slot, new_slot, rest, rest, False, more, kept, target))


def new_roster(k: Layout, m: Memory, after_mem: Memory, p: Ptr, h: Nat, old_slot: Ptr, new_slot: Ptr,
               before: List[Maybe[Nat]], after: List[Maybe[Nat]], edited: Bool,
               path: RosterEdit[k, m, p, h, old_slot, new_slot, before, after, edited],
               kept: OtherWords(m, after_mem, h), target: Eq[after_mem.heap(h)(0), Link(new_slot)]) -> Handles[k, after_mem, p, after]:
    return old_roster(k, after_mem, p, h, new_slot, old_slot, after, before, edited,
        inverse_path(k, m, after_mem, p, h, old_slot, new_slot, before, after, edited, path, kept, target))


def roster_after_register(k: Layout, m: Memory, head: Ptr, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool,
                          before: List[Maybe[Nat]], after: List[Maybe[Nat]],
                          path: RosterEdit[k, m, head, h, Null(), slot, before, after, True]) -> Handles[
        k, registered(m, h, following, n, slot, pending), head, after]:
    return new_roster(k, m, registered(m, h, following, n, slot, pending), head, h, Null(), slot, before, after, True,
        path, registered_other(m, h, following, n, slot, pending), registered_link(m, h, following, n, slot, pending))


def roster_after_unregister(k: Layout, m: Memory, head: Ptr, h: Nat, cache: Ptr, n: Nat, slot: Ptr, pending: Bool,
                            before: List[Maybe[Nat]], after: List[Maybe[Nat]],
                            path: RosterEdit[k, m, head, h, slot, Null(), before, after, True]) -> Handles[
        k, unregistered(m, h, cache, n, pending), head, after]:
    return new_roster(k, m, unregistered(m, h, cache, n, pending), head, h, slot, Null(), before, after, True,
        path, unregistered_other(m, h, cache, n, pending), unregistered_link(m, h, cache, n, pending))


def roster_after_roundtrip(k: Layout, m: Memory, head: Ptr, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool,
                           before: List[Maybe[Nat]], after: List[Maybe[Nat]],
                           path: RosterEdit[k, m, head, h, Null(), slot, before, after, True]) -> Handles[
        k, roundtrip(m, h, following, n, slot, pending), head, before]:
    intermediate = registered(m, h, following, n+1, slot, pending)
    inverse = inverse_path(k, m, intermediate, head, h, Null(), slot, before, after, True, path,
        registered_other(m,h,following,n+1,slot,pending), registered_link(m,h,following,n+1,slot,pending))
    return roster_after_unregister(k, intermediate, head, h, following, n, slot, True, after, before, inverse)


def roundtrip_head(k: Layout, m: Memory, head: Ptr, h: Nat, following: Ptr, n: Nat, slot: Ptr, pending: Bool,
                   original: Eq[cell(m, Global(3), 0), Link(head)]) -> Eq[
        cell(roundtrip(m, h, following, n, slot, pending), Global(3), 0), Link(head)]:
    intermediate=registered(m,h,following,n+1,slot,pending)
    return trans(unregistered_head_unchanged(intermediate,h,following,n,True),
                 trans(registered_head_unchanged(m,h,following,n+1,slot,pending),original))


# Actual selected source completion joined with the existing collector's
# concrete Handles premise. The caller must clear an owning reference before
# removing its registration; this roundtrip theorem uses an empty private
# root and does not erase or transfer a counted reference. Different mutable
# root contents require a corresponding source-bound ownership proof.
def complete_empty_private_roundtrip(w: World, k: Layout, m: Memory, head: Ptr, h: Nat, following: Ptr, n: Nat,
                                     sb: Nat, so: Nat, pending: Bool, before: List[Maybe[Nat]], after: List[Maybe[Nat]],
                                     below: Eq[n<64, True],
                                     cache_head: Eq[cell(m, Global(13), 0), Link(At(h, 0))],
                                     cache_count: Eq[cell(m, Global(14), 0), Count(nonneg(n+1))],
                                     cache_link: Eq[cell(m, At(h, 24), 0), Link(following)],
                                     empty_slot: Eq[cell(m, At(h, 0), 0), Link(Null())],
                                     private_empty: Eq[cell(m, At(sb, so), 0), Link(Null())],
                                     marked: Eq[cell(m, Global(11), 0), Count(nonneg(1))],
                                     cycle: Eq[cell(m, Global(12), 0), Count(request_word(pending))],
                                     head_link: Eq[cell(m, Global(3), 0), Link(head)],
                                     path: RosterEdit[k, m, head, h, Null(), At(sb, so), before, after, True]) -> And[
        Eq[register_then_unregister(w, m, At(sb, so)), Done(roundtrip(m, h, following, n, At(sb, so), pending), Tt())],
        And[Eq[cell(roundtrip(m,h,following,n,At(sb,so),pending),Global(3),0),Link(head)],
            Handles[k, roundtrip(m,h,following,n,At(sb,so),pending), head, before]]]:
    return Both(roundtrip_result(w,m,h,following,n,sb,so,pending,below,cache_head,cache_count,cache_link,empty_slot,marked,cycle),
        Both(roundtrip_head(k,m,head,h,following,n,At(sb,so),pending,head_link),
             roster_after_roundtrip(k,m,head,h,following,n,At(sb,so),pending,before,after,path)))


def complete_registration(w: World, k: Layout, m: Memory, head: Ptr, h: Nat, following: Ptr, n: Nat,
                          sb: Nat, so: Nat, pending: Bool, before: List[Maybe[Nat]], after: List[Maybe[Nat]],
                          positive: Eq[0<n, True], bounded: Eq[n<=64, True],
                          cache_head: Eq[cell(m,Global(13),0),Link(At(h,0))],
                          cache_count: Eq[cell(m,Global(14),0),Count(nonneg(n))],
                          cache_link: Eq[cell(m,At(h,24),0),Link(following)],
                          empty_slot: Eq[cell(m,At(h,0),0),Link(Null())],
                          cycle: Eq[cell(m,Global(12),0),Count(request_word(pending))],
                          head_link: Eq[cell(m,Global(3),0),Link(head)],
                          path: RosterEdit[k,m,head,h,Null(),At(sb,so),before,after,True]) -> And[
        Eq[pcc_gc_scheduler_root_register_handle(w,m,At(sb,so)),Done(registered(m,h,following,n,At(sb,so),pending),At(h,0))],
        And[Eq[cell(registered(m,h,following,n,At(sb,so),pending),Global(3),0),Link(head)],
            Handles[k,registered(m,h,following,n,At(sb,so),pending),head,after]]]:
    return Both(register_result(w,m,h,following,n,sb,so,pending,positive,bounded,cache_head,cache_count,cache_link,empty_slot,cycle),
        Both(trans(registered_head_unchanged(m,h,following,n,At(sb,so),pending),head_link),
             roster_after_register(k,m,head,h,following,n,At(sb,so),pending,before,after,path)))


def complete_withdrawal(w: World, k: Layout, m: Memory, head: Ptr, h: Nat, cache: Ptr, n: Nat,
                        sb: Nat, so: Nat, pending: Bool, before: List[Maybe[Nat]], after: List[Maybe[Nat]],
                        below: Eq[n<64,True],
                        cache_head: Eq[cell(m,Global(13),0),Link(cache)],
                        cache_count: Eq[cell(m,Global(14),0),Count(nonneg(n))],
                        cache_link: Eq[cell(m,At(h,24),0),Link(Null())],
                        slot: Eq[cell(m,At(h,0),0),Link(At(sb,so))],
                        cleared: Eq[cell(m,At(sb,so),0),Link(Null())],
                        marked: Eq[cell(m,Global(11),0),Count(nonneg(1))],
                        cycle: Eq[cell(m,Global(12),0),Count(request_word(pending))],
                        head_link: Eq[cell(m,Global(3),0),Link(head)],
                        path: RosterEdit[k,m,head,h,At(sb,so),Null(),before,after,True]) -> And[
        Eq[pcc_gc_scheduler_root_unregister_handle(w,m,At(h,0)),Done(unregistered(m,h,cache,n,pending),Tt())],
        And[Eq[cell(unregistered(m,h,cache,n,pending),Global(3),0),Link(head)],
            Handles[k,unregistered(m,h,cache,n,pending),head,after]]]:
    return Both(unregister_result(w,m,h,cache,n,sb,so,pending,below,cache_head,cache_count,cache_link,slot,marked,cycle),
        Both(trans(unregistered_head_unchanged(m,h,cache,n,pending),head_link),
             roster_after_unregister(k,m,head,h,cache,n,At(sb,so),pending,before,after,path)))


# A concrete nonvacuous interior-node case. Actual list links 1->2->3;
# the preceding/following owners (4,5) survive, vacancy at 2 becomes a
# registered slot naming 6, and the empty variant can make a full roundtrip.
# This model witness is distinct from the separate actual C execution.
from pcc.proof.collector_refinement import Nodes
from pcc.proof.collector_roots import AnObject, NoObject
from pcc.proof.memory import Cell, Gone, Mem
from pcc.proof.prelude import Just


def sample_heap(q: Ptr, b: Nat, o: Nat) -> Cell:
    match b,o:
        case (1,0):
            return Link(At(7,0))
        case (1,8):
            return Link(At(2,0))
        case (2,0):
            return Link(Null())
        case (2,8):
            return Link(At(3,0))
        case (2,24):
            return Link(Null())
        case (3,0):
            return Link(At(9,0))
        case (3,8):
            return Link(Null())
        case (7,0):
            return Link(At(4,0))
        case (8,0):
            return Link(q)
        case (9,0):
            return Link(At(5,0))
        case (_, _):
            return Gone()


def sample_globals(g: Nat) -> Cell:
    match g:
        case 3:
            return Link(At(1,0))
        case 11:
            return Count(nonneg(1))
        case 12:
            return Count(nonneg(0))
        case 13:
            return Link(At(2,0))
        case 14:
            return Count(nonneg(1))
        case _:
            return Gone()


def sample_memory(q: Ptr) -> Memory:
    return Mem(lambda b: lambda o: sample_heap(q,b,o), sample_globals, 10)


def sample_layout() -> Layout:
    return Nodes(lambda _: False, lambda _: 0, lambda _: False, 10, sample_globals)


def sample_old() -> List[Maybe[Nat]]:
    return Cons(Just(4),Cons(Nothing(),Cons(Just(5),Nil())))


def sample_new(item: Maybe[Nat]) -> List[Maybe[Nat]]:
    return Cons(Just(4),Cons(item,Cons(Just(5),Nil())))


def sample_path(q: Ptr, item: Maybe[Nat], names: Names[q,item]) -> RosterEdit[
        sample_layout(), sample_memory(q), At(1,0), 2, Null(), At(8,0), sample_old(), sample_new(item), True]:
    return KeepNode(At(7,0),At(2,0),Refl(),Refl(),Refl(),Refl(),
        RealSlot(At(4,0),Refl(),Refl(),AnObject(),Refl(),Refl()),
        EditNode(At(3,0),Refl(),Refl(),Refl(),NoSlot(),RealSlot(q,Refl(),Refl(),names,Refl(),Refl()),
            KeepNode(At(9,0),Null(),Refl(),Refl(),Refl(),Refl(),
                RealSlot(At(5,0),Refl(),Refl(),AnObject(),Refl(),Refl()),EndRoster())))


def sample_registered() -> Handles[
        sample_layout(), registered(sample_memory(At(6,0)),2,Null(),1,At(8,0),False),At(1,0),sample_new(Just(6))]:
    return roster_after_register(sample_layout(),sample_memory(At(6,0)),At(1,0),2,Null(),1,At(8,0),False,
        sample_old(),sample_new(Just(6)),sample_path(At(6,0),Just(6),AnObject()))


def sample_empty_roundtrip() -> Handles[
        sample_layout(),roundtrip(sample_memory(Null()),2,Null(),0,At(8,0),False),At(1,0),sample_old()]:
    return roster_after_roundtrip(sample_layout(),sample_memory(Null()),At(1,0),2,Null(),0,At(8,0),False,
        sample_old(),sample_new(Nothing()),sample_path(Null(),Nothing(),NoObject(Refl())))
