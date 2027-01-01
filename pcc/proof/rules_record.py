"""A record at a fixed instance of its declaration.

Field types and arguments are in declaration order. A field may mention
all earlier fields. A neutral is observed through the projection bodies
of the declaration, each under a binder for the subject. A constructor
supplies the argument list directly. A consumer under the field binders
therefore works on both forms, including when its result is a type.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import And, Both, Cons, Empty, Eq, Exists, Just, List, Maybe, Nil, Nothing, Pair, Refl, Tt, Unit, sym, trans
from pcc.proof.rules_consistent import give, give_shifted
from pcc.proof.rules_terms import Sort, Subst, Term, Var, first, ids, shift, shift_put_in, subst, subst_cong, subst_ids, subst_subst
from pcc.proof.rules_typing import At, Fills, Here, OfVar, There, Typed, Valid, as_type, fills_first, typed_subst
from pcc.proof.runtime import Data, Nat, Pi, Type, impossible


type Terms = List[Term]


def scope(ctx: Terms, types: Terms) -> Terms:
    match types:
        case Nil():
            return ctx
        case Cons(a, rest):
            return scope(Cons(a, ctx), rest)


def bind(s: Subst, xs: Terms, i: Nat) -> Term:
    match xs:
        case Nil():
            return s(i)
        case Cons(x, rest):
            return bind(lambda j: give(s, x, j), rest, i)


def Supplied(ctx: Terms, s: Subst, types: Terms, xs: Terms) -> Type:
    match types, xs:
        case (Nil(), Nil()):
            return Unit
        case (Cons(a, more), Cons(x, rest)):
            return And[Typed[ctx, x, subst(s, a)], Supplied(ctx, lambda i: give(s, x, i), more, rest)]
        case (_, _):
            return Empty


def extend(
    outer: Terms, ctx: Terms, s: Subst, ok: Fills(outer, ctx, s), a: Term, x: Term, dx: Typed[ctx, x, subst(s, a)],
    i: Nat, b: Term, at: At[Cons(a, outer), i, b],
) -> Typed[ctx, give(s, x, i), subst(lambda j: give(s, x, j), b)]:
    match i, at:
        case (0, Here(e)):
            return as_type(give_shifted(s, x, b, a, e), dx)
        case (_, There(c, there, e)):
            return as_type(give_shifted(s, x, b, c, e), ok(i - 1)(c)(there))


def fills(
    outer: Terms, ctx: Terms, s: Subst, ok: Fills(outer, ctx, s), types: Terms, xs: Terms, ds: Supplied(ctx, s, types, xs),
) -> Fills(scope(outer, types), ctx, lambda i: bind(s, xs, i)):
    match types, xs:
        case (Nil(), Nil()):
            return ok
        case (Cons(a, more), Cons(x, rest)):
            match ds:
                case Both(dx, tail):
                    return fills(
                        Cons(a, outer), ctx, lambda j: give(s, x, j),
                        lambda i: lambda b: lambda at: extend(outer, ctx, s, ok, a, x, dx, i, b, at), more, rest, tail,
                    )
        case (_, _):
            return impossible(ds)


def variables(ctx: Terms) -> Fills(ctx, ctx, ids):
    return lambda i: lambda a: lambda at: as_type(subst_ids(a), OfVar(at))


def replace(s: Subst, xs: Terms) -> Terms:
    match xs:
        case Nil():
            return Nil()
        case Cons(x, rest):
            return Cons(subst(s, x), replace(s, rest))


def after_give(r: Subst, s: Subst, u: Subst, x: Term, e: Pi[Nat, lambda i: Eq[subst(r, s(i)), u(i)]], i: Nat) -> Eq[
    subst(r, give(s, x, i)), give(u, subst(r, x), i)
]:
    match i:
        case 0:
            return Refl()
        case _:
            return e(i - 1)


def supplied_subst(
    ctx: Terms, new: Terms, r: Subst, ok: Fills(ctx, new, r), s: Subst, u: Subst, e: Pi[Nat, lambda i: Eq[subst(r, s(i)), u(i)]],
    types: Terms, xs: Terms, ds: Supplied(ctx, s, types, xs),
) -> Supplied(new, u, types, replace(r, xs)):
    match types, xs:
        case (Nil(), Nil()):
            return Tt()
        case (Cons(a, more), Cons(x, rest)):
            match ds:
                case Both(dx, tail):
                    return Both(
                        as_type(sym(trans(subst_subst(r, s, a), subst_cong(lambda i: subst(r, s(i)), u, e, a))),
                                typed_subst(ctx, new, r, ok, x, subst(s, a), dx)),
                        supplied_subst(ctx, new, r, ok, lambda j: give(s, x, j), lambda j: give(u, subst(r, x), j),
                                       lambda i: after_give(r, s, u, x, e, i), more, rest, tail),
                    )
        case (_, _):
            return impossible(ds)


class Value(Data):
    """Two ways of supplying the fields of the same record instance."""


@dataclass(frozen=True)
class Subject(Value):
    term: Term


@dataclass(frozen=True)
class Pack(Value):
    args: Terms


def fields(readers: Terms, v: Value) -> Terms:
    match v:
        case Subject(t):
            return replace(lambda i: first(t, i), readers)
        case Pack(xs):
            return xs


def rebuild(readers: Terms, v: Value) -> Value:
    return Pack(fields(readers, v))


def item(xs: Terms, i: Nat) -> Maybe[Term]:
    match xs, i:
        case (Nil(), _):
            return Nothing()
        case (Cons(x, _), 0):
            return Just(x)
        case (Cons(_, rest), _):
            return item(rest, i - 1)


def project(readers: Terms, v: Value, i: Nat) -> Maybe[Term]:
    return item(fields(readers, v), i)


def project_pack(readers: Terms, xs: Terms, i: Nat) -> Eq[project(readers, Pack(xs), i), item(xs, i)]:
    return Refl()


def project_rebuilt(readers: Terms, v: Value, i: Nat) -> Eq[project(readers, rebuild(readers, v), i), project(readers, v, i)]:
    return Refl()


def Nonempty(types: Terms) -> Type:
    match types:
        case Nil():
            return Empty
        case Cons(_, _):
            return Unit


def weaken(i: Nat) -> Term:
    return shift(Var(i))


class Declaration[ctx: Terms, a: Term, types: Terms, readers: Terms](Data):
    """Field bodies for the variable of type a, after fixing all parameters."""


@dataclass(frozen=True)
class Declare[ctx: Terms, a: Term, types: Terms, readers: Terms](Declaration[ctx, a, types, readers]):
    level: Nat
    carrier: Typed[ctx, a, Sort(level)]
    nonempty: Nonempty(types)
    valid: Valid[scope(ctx, types)]
    projections: Supplied(Cons(a, ctx), weaken, types, readers)


def Member(ctx: Terms, a: Term, types: Terms, v: Value) -> Type:
    match v:
        case Subject(t):
            return Typed[ctx, t, a]
        case Pack(xs):
            return Supplied(ctx, ids, types, xs)


def observe(
    ctx: Terms, a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers], v: Value, d: Member(ctx, a, types, v),
) -> Supplied(ctx, ids, types, fields(readers, v)):
    match v:
        case Subject(t):
            match decl:
                case Declare(_, _, _, _, projections):
                    return supplied_subst(
                        Cons(a, ctx), ctx, lambda i: first(t, i), lambda i: lambda b: lambda at: fills_first(ctx, t, a, d, i, b, at),
                        weaken, ids, lambda i: shift_put_in(Var(i), t), types, readers, projections,
                    )
        case Pack(_):
            return d


def rebuild_typed(
    ctx: Terms, a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers], v: Value, d: Member(ctx, a, types, v),
) -> Member(ctx, a, types, rebuild(readers, v)):
    return observe(ctx, a, types, readers, decl, v, d)


def use(readers: Terms, v: Value, t: Term) -> Term:
    """Open a consumer written under the field binders at this record."""
    return subst(lambda i: bind(ids, fields(readers, v), i), t)


def use_typed(
    ctx: Terms, a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers], v: Value, d: Member(ctx, a, types, v),
    t: Term, b: Term, dt: Typed[scope(ctx, types), t, b],
) -> Typed[ctx, use(readers, v, t), use(readers, v, b)]:
    return typed_subst(
        scope(ctx, types), ctx, lambda i: bind(ids, fields(readers, v), i),
        fills(ctx, ctx, ids, variables(ctx), types, fields(readers, v), observe(ctx, a, types, readers, decl, v, d)), t, b, dt,
    )


def eta_at(readers: Terms, v: Value, t: Term) -> Eq[use(readers, rebuild(readers, v), t), use(readers, v, t)]:
    return Refl()


def field_type(s: Subst, types: Terms, xs: Terms, i: Nat) -> Maybe[Term]:
    """Use only the fields preceding i in its type."""
    match types, xs, i:
        case (Cons(a, _), Cons(_, _), 0):
            return Just(subst(s, a))
        case (Cons(_, more), Cons(x, rest), _):
            return field_type(lambda j: give(s, x, j), more, rest, i - 1)
        case (_, _, _):
            return Nothing()


def item_typed(
    ctx: Terms, s: Subst, types: Terms, xs: Terms, ds: Supplied(ctx, s, types, xs), i: Nat, x: Term, e: Eq[item(xs, i), Just(x)],
) -> Exists[Term, lambda b: And[Eq[field_type(s, types, xs, i), Just(b)], Typed[ctx, x, b]]]:
    match types, xs, i:
        case (Cons(a, _), Cons(_, _), 0):
            match ds, e:
                case (Both(dx, _), Refl()):
                    return Pair(subst(s, a), Both(Refl(), dx))
        case (Cons(_, more), Cons(y, rest), _):
            match ds:
                case Both(_, tail):
                    return item_typed(ctx, lambda j: give(s, y, j), more, rest, tail, i - 1, x, e)
        case (Nil(), Nil(), _):
            return impossible(e)
        case (_, _, _):
            return impossible(ds)


def project_typed(
    ctx: Terms, a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers], v: Value, d: Member(ctx, a, types, v),
    i: Nat, x: Term, e: Eq[project(readers, v, i), Just(x)],
) -> Exists[Term, lambda b: And[Eq[field_type(ids, types, fields(readers, v), i), Just(b)], Typed[ctx, x, b]]]:
    return item_typed(ctx, ids, types, fields(readers, v), observe(ctx, a, types, readers, decl, v, d), i, x, e)
