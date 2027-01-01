"""Strict positivity from a typed, unindexed constructor telescope.

Use the existing candidate formation check, including field universes.
The field at offset i is checked in the presence of the p parameters
and i preceding fields. The specification mentions only the raw fields
and their reductions. Its truth is independent of the chosen tower.
"""
from __future__ import annotations

from pcc.proof.prelude import (
    And, Both, Cons, Dec, Empty, Eq, Exists, Just, Maybe, Nil, No, Nothing, Pair, Refl, Yes, decided, sym, trans,
)
from pcc.proof.rules_fits import Small
from pcc.proof.rules_inductive_ref import Positive, read, view, write
from pcc.proof.rules_normal import Normal, Tower, normal_pars, pars_normal
from pcc.proof.rules_record import Terms, item
from pcc.proof.rules_record_decide import Halting
from pcc.proof.rules_record_declaration import Candidate, context, full
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_occurrence import domain_height, normal_at, normalize
from pcc.proof.rules_record_scan import contradiction
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_strict import Other, Strict, View
from pcc.proof.rules_strict_group import Constructor, Telescope, Valid, checked, constructor, valid
from pcc.proof.rules_terms import Term
from pcc.proof.runtime import Fn, Level, Nat, Pi, Type, impossible


def Reduces(p: Nat, j: Nat, a: Maybe[Term]) -> Type:
    match a:
        case Nothing():
            return Empty
        case Just(t):
            return Exists[Term, lambda k: And[Pars[t, k], And[Normal[k], Positive(p, j, k)]]]


def observe(p: Nat, j: Nat, a: Maybe[Term]) -> View:
    match a:
        case Nothing():
            return Other()
        case Just(t):
            return view(p, j, t)


def witness(p: Nat, j: Nat, ts: Terms, h: Halting(ts), i: Nat, ok: Strict(observe(p, j, normal_at(ts, h, i)))) -> Reduces(p, j, item(ts, i)):
    match ts:
        case Nil():
            return impossible(ok)
        case Cons(_, rest):
            match h, i:
                case (Both(Pair(k, Both(run, normal)), _), 0):
                    return Pair(k, Both(run, Both(normal, read(p, j, k, ok))))
                case (Both(_, tail), _):
                    return witness(p, j, rest, tail, i - 1, ok)


def any_run(p: Nat, j: Nat, ts: Terms, h: Halting(ts), i: Nat, ok: Reduces(p, j, item(ts, i))) -> Strict(observe(p, j, normal_at(ts, h, i))):
    match ts:
        case Nil():
            return impossible(ok)
        case Cons(a, rest):
            match h, i:
                case (Both(Pair(k, Both(run, normal)), _), 0):
                    match ok:
                        case Pair(b, Both(path, Both(fixed, field))):
                            match normal_pars(k, normal, pars_normal(a, k, b, fixed, path, run)):
                                case Refl():
                                    return write(p, j, k, normal, field)
                case (Both(_, tail), _):
                    return any_run(p, j, rest, tail, i - 1, ok)


type PositiveFields[p: Nat, ts: Terms] = Pi[Nat, lambda i: Fn[Eq[i < width(ts), True], Reduces(p, i, item(ts, i))]]


def telescope(p: Nat, ts: Terms, h: Halting(ts)) -> Constructor:
    return Telescope(width(ts), lambda i: observe(p, i, normal_at(ts, h, i)), 0, lambda i: False)


def fields(p: Nat, ts: Terms, h: Halting(ts), ok: Valid[telescope(p, ts, h)]) -> PositiveFields[p, ts]:
    match ok:
        case Both(fs, _):
            return lambda i: lambda lt: witness(p, i, ts, h, i, fs(i)(lt))


def all_fields(p: Nat, ts: Terms, h: Halting(ts), ok: PositiveFields[p, ts]) -> Valid[telescope(p, ts, h)]:
    return Both(lambda i: lambda lt: any_run(p, i, ts, h, i, ok(i)(lt)), lambda i: lambda lt: Refl())


def classify(p: Nat, ts: Terms, h: Halting(ts)) -> Dec[PositiveFields[p, ts]]:
    c = telescope(p, ts, h)
    return decided(
        constructor(c), lambda yes: Yes(fields(p, ts, h, valid(c, yes))),
        lambda no: No(lambda e: contradiction(trans(sym(no), checked(c, all_fields(p, ts, h, e))))),
    )


type Admitted[outer: Terms, ps: Terms, level: Nat, ts: Terms] = And[
    Candidate[outer, ps, level, ts], PositiveFields[width(ps), ts]
]


def bound(outer: Terms, ps: Terms, level: Nat, ts: Terms, d: Candidate[outer, ps, level, ts]) -> Nat:
    return domain_height(context(outer, ps, level), ts, full(outer, ps, level, ts, d))


def refuse(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, apart: Fn[PositiveFields[width(ps), ts], Empty],
    h: Admitted[outer, ps, level, ts],
) -> Empty:
    match h:
        case Both(_, e):
            return apart(e)


def admit[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], outer: Terms, ps: Terms, level: Nat, ts: Terms,
    d: Candidate[outer, ps, level, ts], ok: Small[bound(outer, ps, level, ts, d), n],
) -> Dec[Admitted[outer, ps, level, ts]]:
    h = normalize(n, low, tower, context(outer, ps, level), ts, full(outer, ps, level, ts, d), ok)
    match classify(width(ps), ts, h):
        case Yes(e):
            return Yes(Both(d, e))
        case No(apart):
            return No(lambda e: refuse(outer, ps, level, ts, apart, e))
