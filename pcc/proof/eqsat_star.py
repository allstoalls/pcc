"""Eliminate the private state object of an except* statement (PEP 654).

An occurrence number denotes an entire clause, including its type expression.
The selector can fail, miss, or install a matching subgroup. A hit includes
the handler's outgoing exceptions in order. Identities are opaque naturals
and zero as a remaining group means None. The trace records each selection
with its input, each installed and restored exception, and the terminal
merge. No law about a particular split, derive or handler is assumed.

The compiler is responsible for keeping the state private and for lowering
the recorded actions faithfully. The runtime still owns the selector, the
actual handled exception, reference lifetimes and the final merge.
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append, same, same_true
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Data, Fn, Nat, rewrite


class Decision(Data):
    pass


@dataclass(frozen=True)
class Miss(Decision):
    rest: Nat


@dataclass(frozen=True)
class Hit(Decision):
    part: Nat
    rest: Nat
    outgoing: list[Nat]


@dataclass(frozen=True)
class Abort(Decision):
    error: Nat


class Context(Data):
    pass


@dataclass(frozen=True)
class State(Context):
    original: Nat
    rest: Nat
    raised: list[Nat]


def boxed(order: list[Nat], state: Context, choose: Fn[Nat, Nat, Decision],
          merge: Fn[Nat, Nat, list[Nat], Nat]) -> list[Nat]:
    match state:
        case State(original, rest, raised):
            match order:
                case []:
                    match raised, rest:
                        case ([], 0):
                            return []
                        case (_, _):
                            return [merge(original)(rest)(raised)]
                case [i, *later]:
                    match choose(i)(rest):
                        case Abort(error):
                            return [i, rest, error]
                        case Miss(left):
                            return [i, rest, *boxed(later, State(original, left, raised), choose, merge)]
                        case Hit(part, left, outgoing):
                            updated = State(original, left, append(raised, outgoing))
                            return [i, rest, part, original, *boxed(later, updated, choose, merge)]


def slots(order: list[Nat], original: Nat, rest: Nat, raised: list[Nat],
          choose: Fn[Nat, Nat, Decision], merge: Fn[Nat, Nat, list[Nat], Nat]) -> list[Nat]:
    match order:
        case []:
            match rest, raised:
                case (0, []):
                    return []
                case (_, _):
                    return [merge(original)(rest)(raised)]
        case [i, *later]:
            match choose(i)(rest):
                case Abort(error):
                    return [i, rest, error]
                case Miss(left):
                    return [i, rest, *slots(later, original, left, raised, choose, merge)]
                case Hit(part, left, outgoing):
                    pending = append(raised, outgoing)
                    return [i, rest, part, original, *slots(later, original, left, pending, choose, merge)]


def unbox(order: list[Nat], original: Nat, rest: Nat, raised: list[Nat],
          choose: Fn[Nat, Nat, Decision], merge: Fn[Nat, Nat, list[Nat], Nat]) -> Eq[
    boxed(order, State(original, rest, raised), choose, merge),
    slots(order, original, rest, raised, choose, merge)
]:
    match order:
        case []:
            match rest, raised:
                case (0, []):
                    return Refl()
                case (0, [_, *_]):
                    return Refl()
                case (_, []):
                    return Refl()
                case (_, [_, *_]):
                    return Refl()
        case [i, *later]:
            match choose(i)(rest):
                case Abort(_):
                    return Refl()
                case Miss(left):
                    return rewrite(unbox(later, original, left, raised, choose, merge), Refl())
                case Hit(_, left, outgoing):
                    return rewrite(unbox(later, original, left, append(raised, outgoing), choose, merge), Refl())


def accepts(original: list[Nat], proposed: list[Nat]) -> Bool:
    return same(original, proposed)


def sound(original: list[Nat], proposed: list[Nat], caught: Nat,
          choose: Fn[Nat, Nat, Decision], merge: Fn[Nat, Nat, list[Nat], Nat],
          ok: Eq[accepts(original, proposed), True]) -> Eq[
    boxed(original, State(caught, caught, []), choose, merge),
    slots(proposed, caught, caught, [], choose, merge)
]:
    return rewrite(same_true(original, proposed, ok), unbox(proposed, caught, caught, [], choose, merge))
