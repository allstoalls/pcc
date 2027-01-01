"""One positivity test for a whole group, relative to one target.

Constructor types have already been checked to return the right family
at the shared parameters. Their result indices must omit the target.
For a parameter, later binder types in *every* header must also omit it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, both
from pcc.proof.prelude import And, Both, Dec, Eq, No, Yes, decided, sym, trans
from pcc.proof.rules_record_eligible import Absent, Occurs, clear
from pcc.proof.rules_record_scan import contradiction
from pcc.proof.rules_strict import Strict, View, accepts, all_true, cleared, complete, each, every, none, sound
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi


class Constructor(Data):
    """The non-parameter part of a constructor telescope and its result."""


@dataclass(frozen=True)
class Telescope(Constructor):
    count: Nat
    fields: Fn[Nat, View]
    indices: Nat
    hits: Occurs


type Fields[n: Nat, fields: Fn[Nat, View]] = Pi[Nat, lambda i: Fn[Eq[i < n, True], Strict(fields(i))]]
type Valid[c: Constructor] = And[Fields[c.count, c.fields], Absent[c.indices, c.hits]]
type Constructors = Fn[Nat, Constructor]
type Group[n: Nat, cs: Constructors] = Pi[Nat, lambda i: Fn[Eq[i < n, True], Valid[cs(i)]]]
type Parameter[m: Nat, later: Occurs, n: Nat, cs: Constructors] = And[Absent[m, later], Group[n, cs]]


def constructor(c: Constructor) -> Bool:
    return every(c.count, lambda i: accepts(c.fields(i))) and clear(c.indices, c.hits)


def group(n: Nat, cs: Constructors) -> Bool:
    return every(n, lambda i: constructor(cs(i)))


def parameter(m: Nat, later: Occurs, n: Nat, cs: Constructors) -> Bool:
    return clear(m, later) and group(n, cs)


def valid(c: Constructor, h: Eq[constructor(c), True]) -> Valid[c]:
    ok = every(c.count, lambda i: accepts(c.fields(i)))
    fs = each(c.count, lambda i: accepts(c.fields(i)), band_left(ok, clear(c.indices, c.hits), h))
    return Both(lambda i: lambda lt: sound(c.fields(i), fs(i)(lt)),
                none(c.indices, c.hits, band_right(ok, clear(c.indices, c.hits), h)))


def checked(c: Constructor, h: Valid[c]) -> Eq[constructor(c), True]:
    match h:
        case Both(fs, free):
            return both(all_true(c.count, lambda i: accepts(c.fields(i)),
                                 lambda i: lambda lt: complete(c.fields(i), fs(i)(lt))),
                        cleared(c.indices, c.hits, free))


def members(n: Nat, cs: Constructors, h: Eq[group(n, cs), True]) -> Group[n, cs]:
    ok = each(n, lambda i: constructor(cs(i)), h)
    return lambda i: lambda lt: valid(cs(i), ok(i)(lt))


def together(n: Nat, cs: Constructors, h: Group[n, cs]) -> Eq[group(n, cs), True]:
    return all_true(n, lambda i: constructor(cs(i)), lambda i: lambda lt: checked(cs(i), h(i)(lt)))


def permitted(m: Nat, later: Occurs, n: Nat, cs: Constructors, h: Eq[parameter(m, later, n, cs), True]) -> Parameter[m, later, n, cs]:
    return Both(none(m, later, band_left(clear(m, later), group(n, cs), h)),
                members(n, cs, band_right(clear(m, later), group(n, cs), h)))


def allowed(m: Nat, later: Occurs, n: Nat, cs: Constructors, h: Parameter[m, later, n, cs]) -> Eq[parameter(m, later, n, cs), True]:
    match h:
        case Both(free, all_ok):
            return both(cleared(m, later, free), together(n, cs, all_ok))


def decide(n: Nat, cs: Constructors) -> Dec[Group[n, cs]]:
    return decided(group(n, cs), lambda ok: Yes(members(n, cs, ok)),
                   lambda no: No(lambda h: contradiction(trans(sym(no), together(n, cs, h)))))


def infer(m: Nat, later: Occurs, n: Nat, cs: Constructors) -> Dec[Parameter[m, later, n, cs]]:
    return decided(
        parameter(m, later, n, cs), lambda ok: Yes(permitted(m, later, n, cs, ok)),
        lambda no: No(lambda h: contradiction(trans(sym(no), allowed(m, later, n, cs, h)))),
    )
