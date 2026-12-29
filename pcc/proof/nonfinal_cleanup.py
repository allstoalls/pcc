"""Elide exception parking around a root store with no possible callback.

The slot belongs to the current activation. The guarded clear uses exactly
the same store as the protected clear. Its action list comes from the
existing translation of pcc_gc_store_root and _let_go_alone. An empty slot
is unchanged. Store clears the slot. Down decrements a surviving owner's
count. Every other result, including Release, may call arbitrary Python.

The callback can observe or replace the pending exception and record any
trace. The protected path hides the old exception for the duration of the
store and restores it after discarding the callback's error. The fast path
keeps the original exception visible. Only a silent store admits it.

The runtime checks sole-thread mode, an ordinary live header and another
reference or immortality. An immediate needs no header. The conditions are
stable between inspection and the store. Cases outside sole-thread mode
always take the protected path, for any store and callback.
"""

from __future__ import annotations

from pcc.proof.lone_store_source import Down, Event, Store, store_root_alone
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Fn, Nat


def can_clear(alone: Bool, header: Bool, ordinary: Bool, dying: Bool,
              lasting: Bool, others: Bool) -> Bool:
    if not alone:
        return False
    if not header:
        return True
    return ordinary and not dying and (lasting or others)


def run(events: And[Bool, list[Event]], pending: Nat,
        callback: Fn[Nat, And[Nat, list[Nat]]]) -> And[Nat, list[Nat]]:
    match events:
        case Both(True, []):
            return Both(pending, [])
        case Both(True, [Store()]):
            return Both(pending, [])
        case Both(True, [Store(), Down()]):
            return Both(pending, [])
        case _:
            return callback(pending)


def protected(events: And[Bool, list[Event]], pending: Nat,
              callback: Fn[Nat, And[Nat, list[Nat]]]) -> And[Nat, list[Nat]]:
    match run(events, 0, callback):
        case Both(_, trace):
            return Both(pending, trace)


def cleanup(pass_through: Bool, events: And[Bool, list[Event]], pending: Nat,
            callback: Fn[Nat, And[Nat, list[Nat]]]) -> And[Nat, list[Nat]]:
    if pass_through:
        return run(events, pending, callback)
    return protected(events, pending, callback)


def other_threads(header: Bool, ordinary: Bool, dying: Bool, lasting: Bool, others: Bool,
                  events: And[Bool, list[Event]], pending: Nat,
                  callback: Fn[Nat, And[Nat, list[Nat]]]) -> Eq[
    cleanup(can_clear(False, header, ordinary, dying, lasting, others), events, pending, callback),
    protected(events, pending, callback)
]:
    return Refl()


def actions(empty: Bool, header: Bool, ordinary: Bool, lasting: Bool, others: Bool) -> And[Bool, list[Event]]:
    return store_root_alone(empty, False, False, False, False, header, ordinary, lasting, others)


def same_exception_and_callbacks(empty: Bool, header: Bool, ordinary: Bool, dying: Bool,
                                 lasting: Bool, others: Bool, pending: Nat,
                                 callback: Fn[Nat, And[Nat, list[Nat]]]) -> Eq[
    cleanup(can_clear(True, header, ordinary, dying, lasting, others),
            actions(empty, header, ordinary, lasting, others), pending, callback),
    protected(actions(empty, header, ordinary, lasting, others), pending, callback)
]:
    match header, ordinary, dying, lasting, others:
        case (False, _, _, _, _):
            match empty:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case (True, False, _, _, _):
            return Refl()
        case (True, True, True, _, _):
            return Refl()
        case (True, True, False, True, _):
            match empty:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case (True, True, False, False, True):
            match empty:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case (True, True, False, False, False):
            return Refl()
