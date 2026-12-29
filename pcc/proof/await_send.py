"""The call observed at one await-iterator send (Language Reference 3.4).

A send may target the body coroutine itself or a freshly looked-up method.
The loaded-method ABI separates an ordinary receiver from its function.
A custom descriptor, static method or instance attribute already supplies
the callable. A lookup error is terminal. Names and values stand for object
identities. The continuation can observe any argument, return, suspension
or exception, including an alias of the receiver.

The caller selects next, throw and close before entering this protocol.
The proof assumes the runtime's loaded-method lookup and rooted call ABI.
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Bool, Data, Fn, Nat


class Resolution(Data):
    pass


@dataclass(frozen=True)
class Body(Resolution):
    pass


@dataclass(frozen=True)
class Missing(Resolution):
    error: Nat


@dataclass(frozen=True)
class Loaded(Resolution):
    method: Nat
    bind: Bool


class Event(Data):
    pass


@dataclass(frozen=True)
class Resume(Event):
    coroutine: Nat
    value: Nat


@dataclass(frozen=True)
class Lookup(Event):
    owner: Nat


@dataclass(frozen=True)
class Call(Event):
    function: Nat
    arguments: list[Nat]


@dataclass(frozen=True)
class Fail(Event):
    error: Nat


def send_entry(captures: list[Nat], arguments: list[Nat]) -> list[Event]:
    match captures, arguments:
        case ([body], [item]):
            return [Resume(body, item)]
        case _:
            return []


def bound_call(resolution: Resolution, owner: Nat, value: Nat) -> list[Event]:
    arguments = [value]
    match resolution:
        case Body():
            return send_entry([owner], arguments)
        case Missing(error):
            return [Lookup(owner), Fail(error)]
        case Loaded(method, bind):
            leading = [owner] if bind else []
            return [Lookup(owner), Call(method, append(leading, arguments))]


def loaded_call(resolution: Resolution, owner: Nat, value: Nat) -> list[Event]:
    match resolution:
        case Body():
            return [Resume(owner, value)]
        case Missing(error):
            return [Lookup(owner), Fail(error)]
        case Loaded(method, bind):
            roots = [owner, value] if bind else [value]
            return [Lookup(owner), Call(method, roots)]


def same_events(resolution: Resolution, owner: Nat, value: Nat) -> Eq[
    loaded_call(resolution, owner, value), bound_call(resolution, owner, value)
]:
    match resolution:
        case Body():
            return Refl()
        case Missing(_):
            return Refl()
        case Loaded(_, True):
            return Refl()
        case Loaded(_, False):
            return Refl()


def same_outcome(resolution: Resolution, owner: Nat, value: Nat, run: Fn[list[Event], list[Nat]]) -> Eq[
    run(loaded_call(resolution, owner, value)), run(bound_call(resolution, owner, value))
]:
    return cong(run, same_events(resolution, owner, value))
