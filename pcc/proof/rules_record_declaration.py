"""Record declarations at a chosen universe instance.

A record candidate has one unindexed family and one constructor. Its
header abstracts the declared parameters. In the constructor the family
itself is in scope before the parameters and the fields. The result is
the family at those parameters. Other group shapes are excluded by the
kernel's general qualification test.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import And, Both, Cons, Dec, Empty, Eq, Just, Maybe, Nil, No, Nothing, Pair, Tt, Unit, Yes
from pcc.proof.rules_check import as_universe, has_type, infer
from pcc.proof.rules_fits import Small
from pcc.proof.rules_normal import Tower
from pcc.proof.rules_record import Supplied, Terms, scope, variables, weaken
from pcc.proof.rules_record_check import check_fields, check_scope
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_occurrence import Record, append, classify_at, combined, domain_height
from pcc.proof.rules_record_open import instantiate, reconstruct, result, take
from pcc.proof.rules_record_projection import Projection
from pcc.proof.rules_record_specialize import instance, opened, projection, rebuild, specialize, valid_instance
from pcc.proof.rules_terms import App, Prod, Sort, Term, Var, ids, subst
from pcc.proof.rules_typing import More, OfSort, Typed, Valid
from pcc.proof.runtime import Data, Fn, Level, Nat, Type, suc


def header(ps: Terms, level: Nat) -> Term:
    match ps:
        case Nil():
            return Sort(level)
        case Cons(a, more):
            return Prod(a, header(more, level))


def signature(outer: Terms, ps: Terms, level: Nat) -> Terms:
    return Cons(header(ps, level), outer)


def parameters(ps: Terms) -> Terms:
    """Make room for the family name, leaving all parameter references bound."""
    return specialize(weaken, ps)


def context(outer: Terms, ps: Terms, level: Nat) -> Terms:
    return scope(signature(outer, ps, level), parameters(ps))


def FieldsAt(ctx: Terms, ts: Terms, level: Nat) -> Type:
    match ts:
        case Nil():
            return Unit
        case Cons(a, rest):
            return And[Typed[ctx, a, Sort(level)], FieldsAt(Cons(a, ctx), rest, level)]


def fields_at(fuel: Nat, ctx: Terms, valid: Valid[ctx], ts: Terms, level: Nat) -> Maybe[FieldsAt(ctx, ts, level)]:
    match ts:
        case Nil():
            return Just(Tt())
        case Cons(a, rest):
            match has_type(fuel, ctx, a, Sort(level), suc(level), OfSort(), infer(fuel, ctx, a, valid)):
                case Nothing():
                    return Nothing()
                case Just(da):
                    match fields_at(fuel, Cons(a, ctx), More(level, valid, da), rest, level):
                        case Nothing():
                            return Nothing()
                        case Just(tail):
                            return Just(Both(da, tail))


def field_context(ctx: Terms, h: Valid[ctx], ts: Terms, level: Nat, d: FieldsAt(ctx, ts, level)) -> Valid[scope(ctx, ts)]:
    match ts:
        case Nil():
            return h
        case Cons(a, rest):
            match d:
                case Both(da, tail):
                    return field_context(Cons(a, ctx), More(level, h, da), rest, level, tail)


class Candidate[outer: Terms, ps: Terms, level: Nat, ts: Terms](Data):
    """Well-formed domains. A candidate may still be recursive."""


@dataclass(frozen=True)
class Checked[outer: Terms, ps: Terms, level: Nat, ts: Terms](Candidate[outer, ps, level, ts]):
    family: Valid[signature(outer, ps, level)]
    params: Valid[context(outer, ps, level)]
    fields: FieldsAt(context(outer, ps, level), ts, level)


def prepare(fuel: Nat, outer: Terms, h: Valid[outer], ps: Terms, level: Nat, ts: Terms) -> Maybe[Candidate[outer, ps, level, ts]]:
    match as_universe(fuel, outer, header(ps, level), infer(fuel, outer, header(ps, level), h)):
        case Nothing():
            return Nothing()
        case Just(Pair(i, d)):
            family = More(i, h, d)
            match check_scope(fuel, signature(outer, ps, level), family, parameters(ps)):
                case Nothing():
                    return Nothing()
                case Just(params):
                    match fields_at(fuel, context(outer, ps, level), params, ts, level):
                        case Nothing():
                            return Nothing()
                        case Just(fields):
                            return Just(Checked(family, params, fields))


def full(outer: Terms, ps: Terms, level: Nat, ts: Terms, d: Candidate[outer, ps, level, ts]) -> Valid[scope(context(outer, ps, level), ts)]:
    match d:
        case Checked(_, params, fields):
            return field_context(context(outer, ps, level), params, ts, level, fields)


def bound(outer: Terms, ps: Terms, level: Nat, ts: Terms, d: Candidate[outer, ps, level, ts]) -> Nat:
    ctx = signature(outer, ps, level)
    return domain_height(ctx, append(parameters(ps), ts), combined(ctx, parameters(ps), ts, full(outer, ps, level, ts, d)))


type Admitted[outer: Terms, ps: Terms, level: Nat, ts: Terms] = And[
    Candidate[outer, ps, level, ts], Record[1, 0, 1, parameters(ps), ts]
]


def no_record(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, apart: Fn[Record[1, 0, 1, parameters(ps), ts], Empty],
    h: Admitted[outer, ps, level, ts],
) -> Empty:
    match h:
        case Both(_, e):
            return apart(e)


def admit[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], outer: Terms, ps: Terms, level: Nat, ts: Terms,
    d: Candidate[outer, ps, level, ts], ok: Small[bound(outer, ps, level, ts, d), n],
) -> Dec[Admitted[outer, ps, level, ts]]:
    match classify_at(n, low, tower, outer, header(ps, level), 1, 0, 1, parameters(ps), ts, full(outer, ps, level, ts, d), ok):
        case Yes(e):
            return Yes(Both(d, e))
        case No(apart):
            return No(lambda h: no_record(outer, ps, level, ts, apart, h))


def apply(f: Term, xs: Terms) -> Term:
    match xs:
        case Nil():
            return f
        case Cons(x, rest):
            return apply(App(f, x), rest)


class Instance[outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms](Data):
    """A legal application of the family in its signature."""


@dataclass(frozen=True)
class Applied[outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms](Instance[outer, ps, level, ts, xs]):
    declaration: Admitted[outer, ps, level, ts]
    arguments: Supplied(signature(outer, ps, level), ids, parameters(ps), xs)
    carrier: Typed[signature(outer, ps, level), apply(Var(0), xs), Sort(level)]


def specialize_at(
    fuel: Nat, outer: Terms, ps: Terms, level: Nat, ts: Terms, d: Admitted[outer, ps, level, ts], xs: Terms,
) -> Maybe[Instance[outer, ps, level, ts, xs]]:
    match d:
        case Both(Checked(h, _, _), _):
            ctx = signature(outer, ps, level)
            match check_fields(fuel, ctx, h, ids, parameters(ps), xs):
                case Nothing():
                    return Nothing()
                case Just(args):
                    t = apply(Var(0), xs)
                    match has_type(fuel, ctx, t, Sort(level), suc(level), OfSort(), infer(fuel, ctx, t, h)):
                        case Just(carrier):
                            return Just(Applied(d, args, carrier))
                        case Nothing():
                            return Nothing()


def environment(outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms) -> Terms:
    return opened(signature(outer, ps, level), ids, xs, ts)


def valid_open(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs],
) -> Valid[environment(outer, ps, level, ts, xs)]:
    match d:
        case Applied(Both(Checked(family, params, fields), _), args, _):
            ctx = signature(outer, ps, level)
            return valid_instance(ctx, ctx, ids, variables(ctx), parameters(ps), ts, xs, args,
                                  field_context(context(outer, ps, level), params, ts, level, fields), family)


def project(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs],
    i: Nat, inside: Eq[i < width(ts), True],
) -> Projection[
    environment(outer, ps, level, ts, xs), take(ts, lambda j: instance(ids, xs, ts, j)), i,
    result(parameters(ps), ts, lambda j: instance(ids, xs, ts, j), i)
]:
    match d:
        case Applied(_, args, _):
            ctx = signature(outer, ps, level)
            return projection(ctx, ctx, ids, variables(ctx), parameters(ps), ts, xs, args, i, inside)


def eta(
    outer: Terms, ps: Terms, level: Nat, ts: Terms, xs: Terms, d: Instance[outer, ps, level, ts, xs],
    t: Term, a: Term, dt: Typed[scope(context(outer, ps, level), ts), t, a],
) -> And[
    Typed[
        environment(outer, ps, level, ts, xs), instantiate(parameters(ps), ts, lambda j: instance(ids, xs, ts, j), t),
        instantiate(parameters(ps), ts, lambda j: instance(ids, xs, ts, j), a)
    ],
    Eq[instantiate(parameters(ps), ts, lambda j: instance(ids, xs, ts, j), t), subst(lambda j: instance(ids, xs, ts, j), t)]
]:
    """Rebuilding a fresh record from its projections preserves a dependent term and its typing."""
    match d:
        case Applied(_, args, _):
            ctx = signature(outer, ps, level)
            return Both(
                rebuild(ctx, ctx, ids, variables(ctx), parameters(ps), ts, xs, args, t, a, dt),
                reconstruct(parameters(ps), ts, lambda j: instance(ids, xs, ts, j), t),
            )
