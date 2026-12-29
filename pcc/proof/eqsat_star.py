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
from pcc.proof.prelude import Eq, Refl, monus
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


# The native group owner is separate from the clause state. CPython exposes
# three immutable constructor fields. Rebinding args or mutating the public
# dictionary may replace either visible object with any identity. A read
# observes all five identities, including aliases. The field writes are
# private to construction. The runtime owns the actual references.


class Access(Data):
    pass


@dataclass(frozen=True)
class Inspect(Access):
    pass


@dataclass(frozen=True)
class Republish(Access):
    args: Nat
    attributes: Nat


def public_trace(ops: list[Access], message: Nat, children: Nat, display: Nat,
                 args: Nat, attributes: Nat) -> list[Nat]:
    match ops:
        case []:
            return []
        case [Inspect(), *later]:
            rest = public_trace(later, message, children, display, args, attributes)
            return [message, children, display, args, attributes, *rest]
        case [Republish(a, d), *later]:
            return public_trace(later, message, children, display, a, d)


def member(fields: list[Nat], index: Nat) -> Nat:
    match fields:
        case []:
            return 0
        case [first, *rest]:
            if index == 0:
                return first
            return member(rest, monus(index, 1))


def snapshot_trace(ops: list[Access], fields: list[Nat], args: Nat, attributes: Nat) -> list[Nat]:
    match ops:
        case []:
            return []
        case [Inspect(), *later]:
            rest = snapshot_trace(later, fields, args, attributes)
            return [member(fields, 0), member(fields, 1), member(fields, 2), args, attributes, *rest]
        case [Republish(a, d), *later]:
            return snapshot_trace(later, fields, a, d)


def snapshot_stable(ops: list[Access], message: Nat, children: Nat, display: Nat,
                    args: Nat, attributes: Nat) -> Eq[
    public_trace(ops, message, children, display, args, attributes),
    snapshot_trace(ops, [message, children, display], args, attributes)
]:
    match ops:
        case []:
            return Refl()
        case [Inspect(), *later]:
            return rewrite(snapshot_stable(later, message, children, display, args, attributes), Refl())
        case [Republish(a, d), *later]:
            return snapshot_stable(later, message, children, display, a, d)
