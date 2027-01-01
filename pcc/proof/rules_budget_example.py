"""A bound from a typed indexed declaration with one normalization request."""
from __future__ import annotations

from pcc.proof.prelude import Eq, Just, Nil, Refl
from pcc.proof.rules_consistent import holds_nothing
from pcc.proof.rules_extraction import State, answer, replay
from pcc.proof.rules_extraction_examples import ROLL
from pcc.proof.rules_mutual import Typed, prepare
from pcc.proof.rules_normal import Tower, ground, grown, taller
from pcc.proof.rules_quick import from_just
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typed_group import Limits, advance, complete, inspect, limits
from pcc.proof.runtime import Nat, Type


def one(i: Nat, t: Term) -> Type[1]:
    return grown(0, lambda j: lambda a: holds_nothing(j, a), i, t)


def two(i: Nat, t: Term) -> Type[2]:
    return grown(1, lambda j: lambda a: one(j, a), i, t)


def three(i: Nat, t: Term) -> Type[3]:
    return grown(2, lambda j: lambda a: two(j, a), i, t)


def tower() -> Tower[3, lambda i: lambda t: three(i, t)]:
    return taller(2, lambda i: lambda t: two(i, t), taller(1, lambda i: lambda t: one(i, t),
                  taller(0, lambda j: lambda a: holds_nothing(j, a), ground())))


def start() -> State[Nil()]:
    return from_just(replay(0, 0, Nil()), Refl())


def formed() -> Typed[start().ctx, ROLL]:
    return from_just(prepare(1, start().ctx, start().valid, ROLL), Refl())


def bound() -> Limits[Nil(), start(), ROLL, formed()]:
    return from_just(complete(advance(limits(Nil(), start(), ROLL, formed()), lambda i: lambda t: three(i, t), tower())), Refl())


def first() -> Eq[bound().depth, 1]:
    return Refl()


def normal() -> Eq[bound().fuel, 0]:
    return Refl()


def accepted() -> Eq[answer(Nil(), ROLL, inspect(bound().depth, bound().fuel, Nil(), start(), ROLL, formed())), Just(True)]:
    return Refl()
