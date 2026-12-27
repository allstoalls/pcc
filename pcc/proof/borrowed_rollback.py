"""Borrowed-view sentinel and mapped side-word preservation."""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, nat_eq_refl, not_true
from pcc.proof.borrowed_rollback_source import (
    removed_before, remaining_from, clear_lookup, actual_side_remove,
    restore_header, finish_materialized, finish_young_view, clear_age, reset_log,
)
from pcc.proof.collector_refinement import reads_ptr, step
from pcc.proof.lists import append
from pcc.proof.memory import At, Done, Global, Link, Memory, Null, cell, put
from pcc.proof.prelude import Eq, Refl, Tt, cong, Inl, Inr, sym, trans
from pcc.proof.loops import known
from pcc.proof.root_transfer import put_here, stores_link
from pcc.proof.runtime import Bool, Fn, Nat, rewrite, impossible


def avoids(nodes: list[Nat], outer: Nat) -> Bool:
    match nodes:
        case []:
            return True
        case [node, *rest]:
            return not (node==outer) and avoids(rest,outer)


def exact_removed(prefix: list[Nat], outer: Nat, suffix: list[Nat],
        before: Eq[avoids(prefix,outer),True]) -> Eq[
        removed_before(append(prefix,[outer,*suffix]),outer),prefix]:
    match prefix:
        case []:
            return rewrite(nat_eq_refl(outer),Refl())
        case [node,*rest]:
            apart = not_true(node==outer,band_left(not (node==outer),avoids(rest,outer),before))
            rest_before = band_right(not (node==outer),avoids(rest,outer),before)
            return rewrite(apart,cong(lambda xs:[node,*xs],exact_removed(rest,outer,suffix,rest_before)))


def exact_remaining(prefix: list[Nat],outer: Nat,suffix: list[Nat],
        before: Eq[avoids(prefix,outer),True]) -> Eq[
        remaining_from(append(prefix,[outer,*suffix]),outer),[outer,*suffix]]:
    match prefix:
        case []:
            return rewrite(nat_eq_refl(outer),Refl())
        case [node,*rest]:
            apart = not_true(node==outer,band_left(not (node==outer),avoids(rest,outer),before))
            rest_before = band_right(not (node==outer),avoids(rest,outer),before)
            return rewrite(apart,exact_remaining(rest,outer,suffix,rest_before))


def avoids_slot(nodes: list[Nat],slot_of: Fn[Nat,Nat],query: Nat) -> Bool:
    match nodes:
        case []:
            return True
        case [node,*rest]:
            return not (query==slot_of(node)) and avoids_slot(rest,slot_of,query)


def unaffected_word(nodes: list[Nat],slot_of: Fn[Nat,Nat],query: Nat,prior: Nat,
        separate: Eq[avoids_slot(nodes,slot_of,query),True]) -> Eq[
        clear_lookup(nodes,slot_of,query,prior),prior]:
    match nodes:
        case []:
            return Refl()
        case [node,*rest]:
            apart = not_true(query==slot_of(node),band_left(not (query==slot_of(node)),avoids_slot(rest,slot_of,query),separate))
            rest_apart = band_right(not (query==slot_of(node)),avoids_slot(rest,slot_of,query),separate)
            return rewrite(apart,unaffected_word(rest,slot_of,query,prior,rest_apart))


def outer_word_unchanged(prefix: list[Nat],outer: Nat,suffix: list[Nat],
        slot_of: Fn[Nat,Nat],query: Nat,prior: Nat,
        before: Eq[avoids(prefix,outer),True],separate: Eq[avoids_slot(prefix,slot_of,query),True]) -> Eq[
        clear_lookup(removed_before(append(prefix,[outer,*suffix]),outer),slot_of,query,prior),prior]:
    return rewrite(exact_removed(prefix,outer,suffix,before),
        unaffected_word(prefix,slot_of,query,prior,separate))


def zero_stays_zero(nodes: list[Nat],slot_of: Fn[Nat,Nat],query: Nat) -> Eq[
        clear_lookup(nodes,slot_of,query,0),0]:
    match nodes:
        case []:
            return Refl()
        case [node,*rest]:
            match known(query==slot_of(node)):
                case Inl(hit):
                    return rewrite(hit,zero_stays_zero(rest,slot_of,query))
                case Inr(miss):
                    return rewrite(miss,zero_stays_zero(rest,slot_of,query))


def first_slot_cleared(node: Nat,rest: list[Nat],slot_of: Fn[Nat,Nat],prior: Nat) -> Eq[
        clear_lookup([node,*rest],slot_of,slot_of(node),prior),0]:
    return rewrite(nat_eq_refl(slot_of(node)),zero_stays_zero(rest,slot_of,slot_of(node)))


def has_slot(nodes: list[Nat],slot_of: Fn[Nat,Nat],query: Nat) -> Bool:
    match nodes:
        case []:
            return False
        case [node,*rest]:
            if query==slot_of(node):
                return True
            return has_slot(rest,slot_of,query)


def present_slot_cleared(nodes: list[Nat],slot_of: Fn[Nat,Nat],query: Nat,prior: Nat,
        found: Eq[has_slot(nodes,slot_of,query),True]) -> Eq[
        clear_lookup(nodes,slot_of,query,prior),0]:
    match nodes:
        case []:
            return impossible(found)
        case [node,*rest]:
            match known(query==slot_of(node)):
                case Inl(hit):
                    return rewrite(hit,zero_stays_zero(rest,slot_of,query))
                case Inr(miss):
                    reduced: Eq[has_slot(nodes,slot_of,query),has_slot(rest,slot_of,query)] = rewrite(miss,Refl())
                    return rewrite(miss,present_slot_cleared(rest,slot_of,query,prior,trans(sym(reduced),found)))


def exact_prefix_slot_cleared(prefix: list[Nat],outer: Nat,suffix: list[Nat],
        slot_of: Fn[Nat,Nat],query: Nat,prior: Nat,
        before: Eq[avoids(prefix,outer),True],member: Eq[has_slot(prefix,slot_of,query),True]) -> Eq[
        clear_lookup(removed_before(append(prefix,[outer,*suffix]),outer),slot_of,query,prior),0]:
    return rewrite(exact_removed(prefix,outer,suffix,before),
        present_slot_cleared(prefix,slot_of,query,prior,member))


def actual_remove_exact(m: Memory,b: Nat,o: Nat,node: Nat,
        occupied: Eq[cell(m,At(b,o),0),Link(At(node,0))]) -> Eq[
        actual_side_remove(m,At(b,o)),
        Done(put(m,At(b,o),0,Link(Null())),At(node,0))]:
    return step(reads_ptr(m,At(b,o),0,At(node,0),occupied),
        step(stores_link(m,At(b,o),At(node,0),Null(),occupied),Refl()))


def actual_restore_header(m: Memory,outer: Nat,head: Nat,previous: Nat,
        current: Eq[cell(m,Global(6),0),Link(At(head,0))],
        backlink: Eq[cell(m,At(outer,24),0),Link(At(previous,0))]) -> Eq[
        restore_header(m,outer),
        Done(put(put(m,Global(6),0,Link(At(outer,0))),At(outer,24),0,Link(Null())),Tt())]:
    return step(stores_link(m,Global(6),At(head,0),At(outer,0),current),
        stores_link(put(m,Global(6),0,Link(At(outer,0))),At(outer,24),At(previous,0),Null(),backlink))


def restored_global_head(m: Memory,outer: Nat) -> Eq[
        cell(put(put(m,Global(6),0,Link(At(outer,0))),At(outer,24),0,Link(Null())),Global(6),0),
        Link(At(outer,0))]:
    return Refl()


def restored_head(m: Memory,outer: Nat) -> Eq[
        cell(put(put(m,Global(6),0,Link(At(outer,0))),At(outer,24),0,Link(Null())),At(outer,24),0),
        Link(Null())]:
    return put_here(put(m,Global(6),0,Link(At(outer,0))),outer,24,Link(Null()))


def borrowed_materialized_kept(value: Nat) -> Eq[finish_materialized(value,1),value]:
    return Refl()


def borrowed_young_view_kept(value: Nat) -> Eq[finish_young_view(value,1),value]:
    return Refl()


def no_age_commit(young: Nat) -> Eq[clear_age(0,young),False]:
    return Refl()


def borrowed_log_not_reset(commit: Nat) -> Eq[reset_log(commit,1),False]:
    return Refl()
