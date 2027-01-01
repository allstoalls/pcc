"""Check a field telescope, a record value and a dependent use of its fields.

The projection bodies belong to a single specialized record instance.
An accepted value supplies every field in order. The witness for a use
is a derivation in the original context, with no extra typing axiom.
"""
from __future__ import annotations
from pcc.proof.prelude import Both, Cons, Just, Maybe, Nil, Nothing, Pair, Tt
from pcc.proof.rules_check import Found, as_universe, has_type, infer
from pcc.proof.rules_consistent import give
from pcc.proof.rules_record import (
    Declaration, Declare, Member, Pack, Subject, Supplied, Terms, Value, scope, use, use_typed, weaken,
)
from pcc.proof.rules_terms import Subst, Term, ids, subst
from pcc.proof.rules_typing import More, Valid
from pcc.proof.runtime import Nat


def check_scope(fuel: Nat, ctx: Terms, valid: Valid[ctx], types: Terms) -> Maybe[Valid[scope(ctx, types)]]:
    match types:
        case Nil():
            return Just(valid)
        case Cons(a, rest):
            match as_universe(fuel, ctx, a, infer(fuel, ctx, a, valid)):
                case Just(Pair(i, da)):
                    return check_scope(fuel, Cons(a, ctx), More(i, valid, da), rest)
                case Nothing():
                    return Nothing()


def check_fields(fuel: Nat, ctx: Terms, valid: Valid[ctx], s: Subst, types: Terms, xs: Terms) -> Maybe[Supplied(ctx, s, types, xs)]:
    match types, xs:
        case (Nil(), Nil()):
            return Just(Tt())
        case (Cons(a, more), Cons(x, rest)):
            b = subst(s, a)
            match as_universe(fuel, ctx, b, infer(fuel, ctx, b, valid)):
                case Just(Pair(i, db)):
                    match has_type(fuel, ctx, x, b, i, db, infer(fuel, ctx, x, valid)):
                        case Just(dx):
                            match check_fields(fuel, ctx, valid, lambda j: give(s, x, j), more, rest):
                                case Just(ds):
                                    return Just(Both(dx, ds))
                                case Nothing():
                                    return Nothing()
                        case Nothing():
                            return Nothing()
                case Nothing():
                    return Nothing()
        case (_, _):
            return Nothing()


def declaration(fuel: Nat, ctx: Terms, valid: Valid[ctx], a: Term, types: Terms, readers: Terms) -> Maybe[
    Declaration[ctx, a, types, readers]
]:
    match types:
        case Nil():
            return Nothing()
        case Cons(_, _):
            match as_universe(fuel, ctx, a, infer(fuel, ctx, a, valid)), check_scope(fuel, ctx, valid, types):
                case (Just(Pair(i, da)), Just(inner)):
                    match check_fields(fuel, Cons(a, ctx), More(i, valid, da), weaken, types, readers):
                        case Just(projections):
                            return Just(Declare(i, da, Tt(), inner, projections))
                        case Nothing():
                            return Nothing()
                case (_, _):
                    return Nothing()


def check_value(
    fuel: Nat, ctx: Terms, valid: Valid[ctx], a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers], v: Value,
) -> Maybe[Member(ctx, a, types, v)]:
    match v, decl:
        case (Subject(t), Declare(i, da, _, _, _)):
            return has_type(fuel, ctx, t, a, i, da, infer(fuel, ctx, t, valid))
        case (Pack(xs), _):
            return check_fields(fuel, ctx, valid, ids, types, xs)


def infer_use(fuel: Nat, ctx: Terms, valid: Valid[ctx], a: Term, types: Terms, readers: Terms, v: Value, body: Term) -> Maybe[
    Found[ctx, use(readers, v, body)]
]:
    """Infer under the binders, then instantiate the term, its type and its derivation."""
    match declaration(fuel, ctx, valid, a, types, readers):
        case Just(Declare(i, da, size, inner, projections)):
            decl = Declare(i, da, size, inner, projections)
            match check_value(fuel, ctx, valid, a, types, readers, decl, v), infer(fuel, scope(ctx, types), body, inner):
                case (Just(d), Just(Pair(b, dt))):
                    return Just(Pair(use(readers, v, b), use_typed(ctx, a, types, readers, decl, v, d, body, b, dt)))
                case (_, _):
                    return Nothing()
        case Nothing():
            return Nothing()
