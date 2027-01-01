"""Strict positivity of a constructor field, relative to one target.

The machine exposes a normalized head, occurrences in binder domains
and indices, and conversion of group parameters. Older families carry
previously established permissions. No callback decides positivity.
The evidence quantifies over each valid position, including positions
inside arguments of higher kind.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, both, nat_eq_of_eq, nat_eq_true
from pcc.proof.prelude import And, Both, Dec, Empty, Eq, No, Refl, Tt, Unit, Yes, absurd, decided, sym, trans
from pcc.proof.rules_record_eligible import Absent, Occurs, absent, clear, negative
from pcc.proof.rules_record_scan import contradiction, necessary, scan, sufficient
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type


class View(Data):
    """Observations for a group member's name or a parameter's level."""


@dataclass(frozen=True)
class Unused(View):
    """The target is absent from the normalized type or argument."""


@dataclass(frozen=True)
class Other(View):
    """An occurrence under an unsupported head."""


@dataclass(frozen=True)
class Through(View):
    """Open a telescope at fresh variables. No domain may use the target."""

    count: Nat
    domains: Occurs
    result: View


@dataclass(frozen=True)
class Variable(View):
    """A neutral with the target in head position or in its spine."""

    is_target: Bool
    count: Nat
    arguments: Occurs


@dataclass(frozen=True)
class Member(View):
    """A recursive reference, including a reference to a sibling."""

    params: Nat
    indices: Nat
    supplied: Nat
    uniform: Fn[Nat, Bool]
    hits: Occurs


@dataclass(frozen=True)
class Older(View):
    """An application of a previously admitted family."""

    params: Nat
    indices: Nat
    supplied: Nat
    hits: Occurs
    slots: Fn[Nat, View]


@dataclass(frozen=True)
class Argument(View):
    """An occupied slot. Apply its argument to fresh variables down to a sort."""

    positive: Bool
    count: Nat
    domains: Occurs
    is_sort: Bool
    result: Fn[Unit, View]


type Every[n: Nat, test: Fn[Nat, Bool]] = Pi[Nat, lambda i: Fn[Eq[i < n, True], Eq[test(i), True]]]


def every(n: Nat, test: Fn[Nat, Bool]) -> Bool:
    return scan(0, n, lambda pos: test)


def each(n: Nat, test: Fn[Nat, Bool], h: Eq[every(n, test), True]) -> Every[n, test]:
    return lambda i: lambda lt: necessary(0, n, lambda pos: test, h, i, lt)


def all_true(n: Nat, test: Fn[Nat, Bool], h: Every[n, test]) -> Eq[every(n, test), True]:
    return sufficient(0, n, lambda pos: test, h)


def none(n: Nat, hits: Occurs, h: Eq[clear(n, hits), True]) -> Absent[n, hits]:
    return lambda i: lambda lt: absent(hits(i), necessary(0, n, lambda pos: lambda j: not hits(j), h, i, lt))


def cleared(n: Nat, hits: Occurs, h: Absent[n, hits]) -> Eq[clear(n, hits), True]:
    return sufficient(0, n, lambda pos: lambda j: not hits(j), lambda i: lambda lt: negative(hits(i), h(i)(lt)))


def saturated(p: Nat, k: Nat, m: Nat, hits: Occurs) -> Bool:
    return p + k == m and clear(k, hits)


type Spine[p: Nat, k: Nat, m: Nat, hits: Occurs] = And[Eq[p + k, m], Absent[k, hits]]


def spine(p: Nat, k: Nat, m: Nat, hits: Occurs, h: Eq[saturated(p, k, m, hits), True]) -> Spine[p, k, m, hits]:
    return Both(nat_eq_true(p + k, m, band_left(p + k == m, clear(k, hits), h)),
                none(k, hits, band_right(p + k == m, clear(k, hits), h)))


def full(p: Nat, k: Nat, m: Nat, hits: Occurs, h: Spine[p, k, m, hits]) -> Eq[saturated(p, k, m, hits), True]:
    match h:
        case Both(size, free):
            return both(nat_eq_of_eq(p + k, m, size), cleared(k, hits, free))


def accepts(v: View) -> Bool:
    match v:
        case Unused():
            return True
        case Other():
            return False
        case Through(n, ds, b):
            return clear(n, ds) and accepts(b)
        case Variable(same, n, xs):
            return same and clear(n, xs)
        case Member(p, k, m, eq, xs):
            return saturated(p, k, m, xs) and every(p, eq)
        case Older(p, k, m, xs, slots):
            return saturated(p, k, m, xs) and every(p, lambda i: accepts(slots(i)))
        case Argument(pos, n, ds, sort, b):
            return (pos and sort) and (clear(n, ds) and accepts(b(Tt())))


def Strict(v: View) -> Type:
    match v:
        case Unused():
            return Unit
        case Other():
            return Empty
        case Through(n, ds, b):
            return And[Absent[n, ds], Strict(b)]
        case Variable(same, n, xs):
            return And[Eq[same, True], Absent[n, xs]]
        case Member(p, k, m, eq, xs):
            return And[Spine[p, k, m, xs], Every[p, eq]]
        case Older(p, k, m, xs, slots):
            return And[Spine[p, k, m, xs], Pi[Nat, lambda i: Fn[Eq[i < p, True], Strict(slots(i))]]]
        case Argument(pos, n, ds, sort, b):
            return And[And[Eq[pos, True], Eq[sort, True]], And[Absent[n, ds], Strict(b(Tt()))]]


def sound(v: View, h: Eq[accepts(v), True]) -> Strict(v):
    match v:
        case Unused():
            return Tt()
        case Other():
            return contradiction(h)
        case Through(n, ds, b):
            return Both(none(n, ds, band_left(clear(n, ds), accepts(b), h)),
                        sound(b, band_right(clear(n, ds), accepts(b), h)))
        case Variable(same, n, xs):
            return Both(band_left(same, clear(n, xs), h), none(n, xs, band_right(same, clear(n, xs), h)))
        case Member(p, k, m, eq, xs):
            return Both(spine(p, k, m, xs, band_left(saturated(p, k, m, xs), every(p, eq), h)),
                        each(p, eq, band_right(saturated(p, k, m, xs), every(p, eq), h)))
        case Older(p, k, m, xs, slots):
            all_ok = every(p, lambda i: accepts(slots(i)))
            valid = each(p, lambda i: accepts(slots(i)), band_right(saturated(p, k, m, xs), all_ok, h))
            return Both(spine(p, k, m, xs, band_left(saturated(p, k, m, xs), all_ok, h)),
                        lambda i: lambda lt: sound(slots(i), valid(i)(lt)))
        case Argument(pos, n, ds, sort, b):
            ok = band_left(pos and sort, clear(n, ds) and accepts(b(Tt())), h)
            rest = band_right(pos and sort, clear(n, ds) and accepts(b(Tt())), h)
            return Both(Both(band_left(pos, sort, ok), band_right(pos, sort, ok)),
                        Both(none(n, ds, band_left(clear(n, ds), accepts(b(Tt())), rest)),
                             sound(b(Tt()), band_right(clear(n, ds), accepts(b(Tt())), rest))))


def complete(v: View, h: Strict(v)) -> Eq[accepts(v), True]:
    match v:
        case Unused():
            return Refl()
        case Other():
            return absurd(h)
        case Through(n, ds, b):
            match h:
                case Both(free, inside):
                    return both(cleared(n, ds, free), complete(b, inside))
        case Variable(same, n, xs):
            match h:
                case Both(head, free):
                    return both(head, cleared(n, xs, free))
        case Member(p, k, m, eq, xs):
            match h:
                case Both(shape, params):
                    return both(full(p, k, m, xs, shape), all_true(p, eq, params))
        case Older(p, k, m, xs, slots):
            match h:
                case Both(shape, args):
                    return both(full(p, k, m, xs, shape), all_true(
                        p, lambda i: accepts(slots(i)), lambda i: lambda lt: complete(slots(i), args(i)(lt))
                    ))
        case Argument(pos, n, ds, sort, b):
            match h:
                case Both(Both(allowed, ends), Both(free, inside)):
                    return both(both(allowed, ends), both(cleared(n, ds, free), complete(b(Tt()), inside)))


def decide(v: View) -> Dec[Strict(v)]:
    return decided(accepts(v), lambda ok: Yes(sound(v, ok)),
                   lambda no: No(lambda h: contradiction(trans(sym(no), complete(v, h)))))
