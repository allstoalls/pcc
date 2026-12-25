"""Source-bound ordinary Java handler ownership obligations.

One entry-null slot per acquired registered handle, with distinct live owner
tokens and an exception token absent from the pending owners, are the local
emitter protocol premises. A token is a managed handle address, not the
possibly aliased object's address. No claim is made about concurrent GC,
allocation failure, unknown codegen, failed initialization or checked catch
flow. The actual source extraction independently binds the reviewed owner
inventory and derives the clear/drop, delivery and matching event terms.
"""
from __future__ import annotations

from pcc.proof.java_catch_source import (
    Action, AtSlot, Cleaned, Clear, ClearDelivery, ClearPending, Drop, Enclosing,
    EnterCleanup, InstallCatch, InstallDelivery, Result, RetireLocals, Resume,
    Selected, Slot, bind_owner, capture_landing, clean_pending, escape_owner,
    raise_local, select,
)
from pcc.proof.lists import append
from pcc.proof.memory import Null, Ptr, same_ptr
from pcc.proof.prelude import Eq, Refl, trans
from pcc.proof.runtime import Bool, Nat, linear, rewrite


def clear_all(slots: list[Slot]) -> list[Slot]:
    match slots:
        case []:
            return []
        case [AtSlot(index, owner), *rest]:
            return [AtSlot(index, Null()), *clear_all(rest)]


def reverse_clear_drop(slots: list[Slot]) -> list[Action]:
    match slots:
        case []:
            return []
        case [AtSlot(index, owner), *rest]:
            return append(reverse_clear_drop(rest), [Clear(index), Drop(owner)])


def pending_cleanup_contract(slots: list[Slot], locals: list[Slot], exception: Ptr) -> Eq[
        clean_pending(slots, locals, exception),
        Cleaned(clear_all(slots), reverse_clear_drop(slots), locals, exception)]:
    """Induction over all entry slots, including unarmed null slots."""
    match slots:
        case []:
            return Refl()
        case [AtSlot(index, owner), *rest]:
            return rewrite(pending_cleanup_contract(rest, locals, exception), Refl())


def event_count(token: Ptr, action: Action) -> Nat:
    match action:
        case Drop(owner):
            return 1 if same_ptr(token, owner) else 0
        case _:
            return 0


def drop_count(token: Ptr, events: list[Action]) -> Nat:
    match events:
        case []:
            return 0
        case [action, *rest]:
            return event_count(token, action) + drop_count(token, rest)


def slot_count(token: Ptr, slots: list[Slot]) -> Nat:
    match slots:
        case []:
            return 0
        case [AtSlot(index, owner), *rest]:
            return (1 if same_ptr(token, owner) else 0) + slot_count(token, rest)


def counts_append(token: Ptr, xs: list[Action], ys: list[Action]) -> Eq[
        drop_count(token, append(xs, ys)), drop_count(token, xs) + drop_count(token, ys)]:
    match xs:
        case []:
            return linear()
        case [action, *rest]:
            return linear(counts_append(token, rest, ys))


def count_each_slot(token: Ptr, slots: list[Slot]) -> Eq[
        drop_count(token, reverse_clear_drop(slots)), slot_count(token, slots)]:
    match slots:
        case []:
            return Refl()
        case [AtSlot(index, owner), *rest]:
            return linear(counts_append(token, reverse_clear_drop(rest), [Clear(index), Drop(owner)]),
                          count_each_slot(token, rest))


def cleanup_events(result: Result) -> list[Action]:
    match result:
        case Cleaned(_, events, _, _):
            return events


def retires_exactly_one(token: Ptr, slots: list[Slot], locals: list[Slot], exception: Ptr,
                        unique: Eq[slot_count(token, slots), 1]) -> Eq[
        drop_count(token, cleanup_events(clean_pending(slots, locals, exception))), 1]:
    return rewrite(pending_cleanup_contract(slots, locals, exception),
        trans(count_each_slot(token, slots), unique))


def protects_incoming(slots: list[Slot], locals: list[Slot], exception: Ptr,
                      absent: Eq[slot_count(exception, slots), 0]) -> Eq[
        drop_count(exception, cleanup_events(clean_pending(slots, locals, exception))), 0]:
    return rewrite(pending_cleanup_contract(slots, locals, exception),
        trans(count_each_slot(exception, slots), absent))


def local_throw_transfer(owner: Ptr) -> Eq[raise_local(owner),
        [InstallDelivery(owner), ClearPending(), EnterCleanup()]]:
    return Refl()


def landing_captures_before_cleanup(owner: Ptr) -> Eq[capture_landing(owner),
        [InstallDelivery(owner), EnterCleanup()]]:
    return Refl()


def catch_transfer(owner: Ptr, previous: Ptr) -> Eq[bind_owner(owner, previous),
        [InstallCatch(owner), ClearDelivery(), Drop(previous)]]:
    return Refl()


def unmatched_escape(owner: Ptr) -> Eq[escape_owner(owner),
        [RetireLocals(), ClearDelivery(), Resume(owner)]]:
    return Refl()


def ordered_match_head(rest: list[Bool], owner: Ptr, index: Nat) -> Eq[
        select([True, *rest], owner, index), Selected(index, owner)]:
    return Refl()


def unmatched_type_advances(rest: list[Bool], owner: Ptr, index: Nat) -> Eq[
        select([False, *rest], owner, index), select(rest, owner, index + 1)]:
    return Refl()


def no_type_match_resumes(owner: Ptr, index: Nat) -> Eq[
        select([], owner, index), Enclosing(owner)]:
    return Refl()
