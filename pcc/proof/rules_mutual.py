"""Typed raw syntax for one group at an explicit universe instance.

The shared parameters and each member's indices are in binder order.
Headers are numbered by slot, newest first. No header can see this
group. In a constructor the scope is outer names, group, parameters,
then its own preceding fields. Results are terms, never implied.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both, Cons, Empty, Eq, Just, List, Maybe, Nil, Nothing, Pair, Refl, Tt, Unit, Yes, cong, decided, trans
from pcc.proof.rules_check import as_universe, infer
from pcc.proof.rules_normal import Normal
from pcc.proof.rules_record import Terms, scope
from pcc.proof.rules_record_check import check_scope
from pcc.proof.rules_record_declaration import FieldsAt, apply, fields_at, header
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_occurrence import append
from pcc.proof.rules_record_specialize import specialize
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_spine import NormalArgs, Opened, Uniform, conversion, matches, parameter, run, split
from pcc.proof.rules_strict import each, every
from pcc.proof.rules_syntax import same_term
from pcc.proof.rules_terms import Term, Var, rename
from pcc.proof.rules_typing import More, Valid
from pcc.proof.runtime import Data, Nat, Type, suc
from pcc.proof.terminate import same_number


class Header(Data):
    pass


@dataclass(frozen=True)
class Family(Header):
    indices: Terms
    level: Nat


class Constructor(Data):
    pass


@dataclass(frozen=True)
class Build(Constructor):
    owner: Nat
    fields: Terms
    result: Term


type Headers = List[Header]
type Constructors = List[Constructor]


class Group(Data):
    pass


@dataclass(frozen=True)
class Mutual(Group):
    params: Terms
    headers: Headers
    constructors: Constructors


def count(hs: Headers) -> Nat:
    match hs:
        case Nil():
            return 0
        case Cons(_, more):
            return suc(count(more))


def at(hs: Headers, slot: Nat) -> Maybe[Header]:
    match hs, slot:
        case (Nil(), _):
            return Nothing()
        case (Cons(h, _), 0):
            return Just(h)
        case (Cons(_, rest), _):
            return at(rest, slot - 1)


def kind(ps: Terms, h: Header, older: Headers) -> Term:
    return rename(lambda i: i + count(older), header(append(ps, h.indices), h.level))


def signature(outer: Terms, ps: Terms, hs: Headers) -> Terms:
    match hs:
        case Nil():
            return outer
        case Cons(h, older):
            return Cons(kind(ps, h, older), signature(outer, ps, older))


def parameters(ps: Terms, hs: Headers) -> Terms:
    return specialize(lambda i: Var(i + count(hs)), ps)


def context(outer: Terms, ps: Terms, hs: Headers) -> Terms:
    return scope(signature(outer, ps, hs), parameters(ps, hs))


def Indices(ctx: Terms, hs: Headers) -> Type:
    match hs:
        case Nil():
            return Unit
        case Cons(h, more):
            return And[FieldsAt(ctx, h.indices, h.level), Indices(ctx, more)]


def indices(fuel: Nat, ctx: Terms, d: Valid[ctx], hs: Headers) -> Maybe[Indices(ctx, hs)]:
    match hs:
        case Nil():
            return Just(Tt())
        case Cons(h, more):
            match fields_at(fuel, ctx, d, h.indices, h.level), indices(fuel, ctx, d, more):
                case (Just(ds), Just(tail)):
                    return Just(Both(ds, tail))
                case _:
                    return Nothing()


def introduce(fuel: Nat, outer: Terms, d: Valid[outer], ps: Terms, hs: Headers) -> Maybe[Valid[signature(outer, ps, hs)]]:
    match hs:
        case Nil():
            return Just(d)
        case Cons(h, older):
            match introduce(fuel, outer, d, ps, older):
                case Nothing():
                    return Nothing()
                case Just(prev):
                    ctx = signature(outer, ps, older)
                    t = kind(ps, h, older)
                    match as_universe(fuel, ctx, t, infer(fuel, ctx, t, prev)):
                        case Nothing():
                            return Nothing()
                        case Just(Pair(i, dt)):
                            return Just(More(i, prev, dt))


def domains(c: Constructor) -> Terms:
    return append(c.fields, Cons(c.result, Nil()))


def One(ctx: Terms, c: Constructor, h: Maybe[Header]) -> Type:
    match h:
        case Nothing():
            return Empty
        case Just(family):
            return FieldsAt(ctx, domains(c), family.level)


def one(fuel: Nat, ctx: Terms, d: Valid[ctx], c: Constructor, h: Maybe[Header]) -> Maybe[One(ctx, c, h)]:
    match h:
        case Nothing():
            return Nothing()
        case Just(family):
            return fields_at(fuel, ctx, d, domains(c), family.level)


def Checked(ctx: Terms, hs: Headers, cs: Constructors) -> Type:
    match cs:
        case Nil():
            return Unit
        case Cons(c, more):
            return And[One(ctx, c, at(hs, c.owner)), Checked(ctx, hs, more)]


def check(fuel: Nat, ctx: Terms, d: Valid[ctx], hs: Headers, cs: Constructors) -> Maybe[Checked(ctx, hs, cs)]:
    match cs:
        case Nil():
            return Just(Tt())
        case Cons(c, more):
            match one(fuel, ctx, d, c, at(hs, c.owner)), check(fuel, ctx, d, hs, more):
                case (Just(ds), Just(tail)):
                    return Just(Both(ds, tail))
                case _:
                    return Nothing()


class Formed[outer: Terms, g: Group](Data):
    """Evidence of type formation, before checking the result head and positivity."""


@dataclass(frozen=True)
class TypedGroup[outer: Terms, g: Group](Formed[outer, g]):
    nonempty: Eq[0 < count(g.headers), True]
    params: Valid[scope(outer, g.params)]
    indices: Indices(scope(outer, g.params), g.headers)
    names: Valid[signature(outer, g.params, g.headers)]
    binders: Valid[context(outer, g.params, g.headers)]
    constructors: Checked(context(outer, g.params, g.headers), g.headers, g.constructors)


def form(fuel: Nat, outer: Terms, d: Valid[outer], g: Group) -> Maybe[Formed[outer, g]]:
    match g:
        case Mutual(ps, Nil(), cs):
            return Nothing()
        case Mutual(ps, Cons(h, more), cs):
            hs = Cons(h, more)
            match check_scope(fuel, outer, d, ps), introduce(fuel, outer, d, ps, hs):
                case (Just(dp), Just(names)):
                    ctx = signature(outer, ps, hs)
                    match indices(fuel, scope(outer, ps), dp, hs), check_scope(fuel, ctx, names, parameters(ps, hs)):
                        case (Just(di), Just(scope_ok)):
                            match check(fuel, context(outer, ps, hs), scope_ok, hs, cs):
                                case Just(ds):
                                    return Just(TypedGroup(Refl(), dp, di, names, scope_ok, ds))
                                case Nothing():
                                    return Nothing()
                        case _:
                            return Nothing()
                case _:
                    return Nothing()


def owner(p: Nat, c: Constructor) -> Term:
    return Var(width(c.fields) + p + c.owner)


class Result[p: Nat, c: Constructor, h: Header](Data):
    """The declared member applied to uniform parameters and exactly its indices."""


@dataclass(frozen=True)
class Returns[p: Nat, c: Constructor, h: Header](Result[p, c, h]):
    form: Term
    args: Terms
    run: Pars[c.result, form]
    normal: Normal[form]
    equation: Eq[apply(owner(p, c), args), form]
    normals: NormalArgs(args)
    arity: Eq[p + width(h.indices), width(args)]
    parameters: Uniform[p, width(c.fields), args]


def result(fuel: Nat, p: Nat, c: Constructor, h: Header) -> Maybe[Result[p, c, h]]:
    match run(fuel, c.result):
        case Nothing():
            return Nothing()
        case Just(Pair(k, Both(path, nk))):
            match split(k, nk):
                case Opened(root, xs, _, _, nf, e):
                    match same_term(owner(p, c), root), same_number(p + width(h.indices), width(xs)):
                        case (Yes(head), Yes(size)):
                            j = width(c.fields)
                            return decided(
                                every(p, lambda i: matches(xs, nf, i, parameter(p, j, i))),
                                lambda ok: Just(Returns(
                                    k, xs, path, nk, trans(cong(lambda f: apply(f, xs), head), e), nf, size,
                                    lambda i: lambda lt: conversion(xs, nf, i, parameter(p, j, i),
                                        each(p, lambda r: matches(xs, nf, r, parameter(p, j, r)), ok)(i)(lt)),
                                )),
                                lambda no: Nothing(),
                            )
                        case _:
                            return Nothing()


def ReturnsTo(p: Nat, c: Constructor, h: Maybe[Header]) -> Type:
    match h:
        case Nothing():
            return Empty
        case Just(family):
            return Result[p, c, family]


def returns_to(fuel: Nat, p: Nat, c: Constructor, h: Maybe[Header]) -> Maybe[ReturnsTo(p, c, h)]:
    match h:
        case Nothing():
            return Nothing()
        case Just(family):
            return result(fuel, p, c, family)


def Results(p: Nat, hs: Headers, cs: Constructors) -> Type:
    match cs:
        case Nil():
            return Unit
        case Cons(c, more):
            return And[ReturnsTo(p, c, at(hs, c.owner)), Results(p, hs, more)]


def results(fuel: Nat, p: Nat, hs: Headers, cs: Constructors) -> Maybe[Results(p, hs, cs)]:
    match cs:
        case Nil():
            return Just(Tt())
        case Cons(c, more):
            match returns_to(fuel, p, c, at(hs, c.owner)), results(fuel, p, hs, more):
                case (Just(r), Just(rs)):
                    return Just(Both(r, rs))
                case _:
                    return Nothing()


type Typed[outer: Terms, g: Group] = And[Formed[outer, g], Results(width(g.params), g.headers, g.constructors)]


def prepare(fuel: Nat, outer: Terms, d: Valid[outer], g: Group) -> Maybe[Typed[outer, g]]:
    match form(fuel, outer, d, g):
        case Nothing():
            return Nothing()
        case Just(formed):
            match results(fuel, width(g.params), g.headers, g.constructors):
                case Nothing():
                    return Nothing()
                case Just(rs):
                    return Just(Both(formed, rs))
